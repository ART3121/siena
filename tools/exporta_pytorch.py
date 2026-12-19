"""Exporta uma rede PyTorch para a descrição da rede.

Uso:  python3 tools/exporta_pytorch.py MODELO.py:NOME [PESOS.pt] ENTRADA SAIDA.json

  MODELO.py:NOME  o arquivo Python que define a rede e o que construir nele:
                  uma classe ou função, chamada sem argumentos (MinhaRede),
                  uma chamada (MinhaRede(7)) ou uma variável que já é o modelo
  PESOS.pt        o state_dict, de torch.save(modelo.state_dict(), "PESOS.pt");
                  sem ele valem os pesos que NOME traz
  ENTRADA         a forma de uma amostra, sem o lote: 7 para um vetor de 7
                  números, 2x32 para uma sequência de 2 canais e 32 posições
                  (canais primeiro, como o Conv1d recebe)

Precisa de torch e numpy: o ambiente em que a rede foi treinada já serve.
Sem instalar nada no sistema:

    uv run --no-project --python 3.12 --with torch --with numpy \
        python tools/exporta_pytorch.py ...

(no Linux o torch do PyPI vem com as bibliotecas de CUDA, que o exportador
não usa: ele roda na CPU)

O arquivo de pesos do PyTorch não guarda a arquitetura: a rede é o código do
forward. Por isso este exportador, ao contrário de exporta_keras.py, precisa
do PyTorch instalado e executa MODELO.py (só use arquivo seu; o treino tem de
estar dentro de `if __name__ == "__main__":`, ou roda de novo aqui). Ele põe
o modelo em modo de inferência, segue o forward com o torch.fx e traduz cada
operação para a camada do Keras que faz o mesmo. Daí em diante o trabalho é
de exporta_keras.py: a dobra da normalização em lote e o formato da saída,
que estão descritos lá.

Operações aceitas, como módulo (nn.ReLU), função (F.relu, torch.relu) ou
método do tensor (x.relu()):
  Linear
  Conv1d              sem dilatação nem grupos, preenchimento de zeros;
                      padding 0 ("valid"), ou "same" (núcleo // 2 de cada
                      lado) com passo 1 e núcleo ímpar
  ReLU                vira a ativação da camada anterior
  Softmax, LogSoftmax só no fim da rede; saem como "softmax", que o
                      quantizador deixa de fora (a maior saída é a mesma)
  BatchNorm1d         some da rede: é dobrada numa vizinha
  Flatten, Unflatten, view, reshape, flatten, unsqueeze, squeeze, permute,
  transpose           só mudam a forma (ver a ordem das ativações, abaixo)
  Dropout, Identity, contiguous, float
                      não existem na inferência
Qualquer outra encerra com erro, e também a rede que não é uma cadeia de
camadas (soma de ramos, concatenação) e o forward com desvio que depende dos
valores. Linear e Conv1d sem viés (bias=False) saem com viés zero.

A ordem das ativações. O PyTorch guarda uma sequência com os canais primeiro,
[canais][posições]; a descrição a quer posição por posição, com os canais de
cada posição juntos, que é a ordem em que o hardware a percorre. O exportador
acompanha para onde cada ativação vai em cada view, flatten e permute, e
reordena os pesos: as colunas do Linear que vem depois de um flatten, por
exemplo. O que isso pede de quem usa:
  - Quando a entrada do modelo é uma sequência de mais de um canal, a entrada
    da rede exportada é a sequência que o primeiro Conv1d lê, posição por
    posição, e não o tensor de entrada achatado. O exportador avisa e grava
    "ordem_entrada" na descrição: a amostra na ordem da descrição é
    x.reshape(-1)[ordem_entrada]. Os dados que vão para o quantizador têm de
    estar nessa ordem. Vale o mesmo para a saída de uma rede que termina em
    Conv1d ("ordem_saida").
  - Um Conv1d ou BatchNorm1d no meio da rede só é aceito sobre uma sequência
    que saiu de outro Conv1d. Depois de um Linear, view(N, canais, posições)
    não dá a ordem certa: use view(N, posições, canais).permute(0, 2, 1).

Antes de gravar, a descrição é calculada em numpy sobre CONFERE entradas
sorteadas e comparada com a saída do próprio modelo. Se as duas diferem, nada
é gravado.
"""
import copy
import importlib.util
import pathlib
import re
import sys

import numpy as np
import torch
import torch.fx
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))      # exporta_keras.py
from exporta_keras import exporta, grava  # noqa: E402

LOTE = 2            # amostras do lote com que o forward é seguido
CONFERE = 256       # entradas sorteadas da conferência contra o modelo
TOLERANCIA = 1e-9   # diferença aceita na conferência, relativa a 1 + a maior |saída| da amostra
TOLERANCIA_32 = 1e-4            # idem, se o modelo só roda em float de 32 bits

FORMA_METODOS = ("view", "reshape", "flatten", "unsqueeze", "squeeze", "permute", "transpose")
FORMA_FUNCOES = (torch.flatten, torch.reshape, torch.unsqueeze, torch.squeeze, torch.permute, torch.transpose)
FORMA_MODULOS = (nn.Flatten, nn.Unflatten)
NADA_METODOS = ("contiguous", "float")
NADA_MODULOS = (nn.Identity, nn.Dropout, nn.Dropout1d, nn.AlphaDropout)
DROPOUT_FUNCOES = (F.dropout, F.dropout1d, F.alpha_dropout)
RELU_FUNCOES = (F.relu, torch.relu)
SOFTMAX_FUNCOES = {F.softmax: "softmax", torch.softmax: "softmax",
                   F.log_softmax: "log_softmax", torch.log_softmax: "log_softmax"}
ACEITAS = "Linear, Conv1d, BatchNorm1d, ReLU, Softmax e LogSoftmax no fim, Dropout, Flatten e mudanças de forma"


class Recusa(Exception):
    """a rede tem algo que o exportador não aceita"""


def carrega(alvo, arq_pesos):
    """o modelo de MODELO.py:NOME, com os pesos de arq_pesos se houver, em modo de inferência"""
    corte = alvo.find(".py:")
    if corte < 0:
        raise Recusa("o modelo é MODELO.py:NOME, o arquivo e a classe (ou a chamada que constrói a rede)")
    arq, nome = pathlib.Path(alvo[:corte + 3]), alvo[corte + 4:]
    if not arq.exists():
        raise Recusa("%s não existe" % arq)
    sys.path.insert(0, str(arq.resolve().parent))       # o arquivo do modelo importa os vizinhos dele
    spec = importlib.util.spec_from_file_location("_siena_" + arq.stem, arq)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    try:
        modelo = eval(nome, vars(modulo))
        if not isinstance(modelo, nn.Module) and callable(modelo):
            modelo = modelo()
    except Exception as e:
        raise Recusa("%s em %s: %s: %s" % (nome, arq.name, type(e).__name__, e)) from None
    if not isinstance(modelo, nn.Module):
        raise Recusa("%s em %s é %s, e não um torch.nn.Module" % (nome, arq.name, type(modelo).__name__))
    if arq_pesos:
        if not pathlib.Path(arq_pesos).exists():
            raise Recusa("%s não existe" % arq_pesos)
        try:
            estado = torch.load(arq_pesos, map_location="cpu", weights_only=True)
        except Exception as e:
            raise Recusa("%s não foi lido como um state_dict, o arquivo de torch.save(modelo.state_dict(), ...); o "
                         "modelo inteiro, de torch.save(modelo, ...), não serve: %s"
                         % (pathlib.Path(arq_pesos).name, str(e).split("\n")[0])) from None
        for chave in ("state_dict", "model_state_dict"):        # um checkpoint com mais coisas dentro
            if isinstance(estado, dict) and isinstance(estado.get(chave), dict):
                estado = estado[chave]
        try:
            modelo.load_state_dict(estado)
        except Exception as e:
            raise Recusa("%s não é o state_dict de %s: %s" % (pathlib.Path(arq_pesos).name, nome, e)) from None
    return modelo.cpu().eval()


def canonica(canais, posicoes):
    """a ordem da descrição numa sequência do PyTorch: [canal][posição] fica em posição * canais + canal"""
    return np.arange(posicoes * canais).reshape(posicoes, canais).T


def numpy64(t):
    return t.detach().cpu().numpy().astype(np.float64)


def tem_tensor(v):
    if isinstance(v, (tuple, list)):
        return any(tem_tensor(i) for i in v)
    return isinstance(v, torch.Tensor)


def descreve(no, modulos):
    if no.op == "call_module":
        return "%s (%s)" % (no.target, type(modulos[no.target]).__name__)
    if no.op == "call_method":
        return "x.%s()" % no.target
    return getattr(no.target, "__name__", str(no.target)) + "()"


def classifica(no, modulos):
    """o que o nó é para o exportador, e o módulo dele se for um"""
    if no.op == "call_module":
        m = modulos[no.target]
        for tipo, nome in ((nn.Linear, "linear"), (nn.Conv1d, "conv"), (nn.BatchNorm1d, "norm"), (nn.ReLU, "relu"),
                           (nn.Softmax, "softmax"), (nn.LogSoftmax, "log_softmax")):
            if type(m) is tipo:
                return nome, m
        return ("forma" if type(m) in FORMA_MODULOS else "nada" if type(m) in NADA_MODULOS else None), m
    if no.op == "call_method":
        if no.target in ("relu", "softmax", "log_softmax"):
            return no.target, None
        return ("forma" if no.target in FORMA_METODOS else "nada" if no.target in NADA_METODOS else None), None
    if no.op == "call_function":
        if no.target in SOFTMAX_FUNCOES:
            return SOFTMAX_FUNCOES[no.target], None
        if no.target in DROPOUT_FUNCOES:
            if no.kwargs.get("training", True) is not False:
                raise Recusa("%s com training=True: o dropout continua ligado na inferência; passe "
                             "training=self.training" % descreve(no, modulos))
            return "nada", None
        return ("relu" if no.target in RELU_FUNCOES else "forma" if no.target in FORMA_FUNCOES else None), None
    return None, None


def traduz(modelo, entrada):
    """as camadas do Keras que fazem o que o forward faz, e os pesos delas nas convenções do Keras

    Devolve a lista de camadas (como a do config.json do Keras), os conjuntos de cada camada por nome,
    a ordem da entrada e a da saída (para cada índice da descrição, o índice no tensor achatado do
    PyTorch) e a ativação do fim ("softmax", "log_softmax" ou None).
    """
    try:
        gm = torch.fx.symbolic_trace(modelo)
    except Exception as e:
        raise Recusa("o torch.fx não conseguiu seguir o forward, que tem de ser uma sequência fixa de operações, "
                     "sem desvio que dependa dos valores: %s" % e) from None
    torch.manual_seed(2026)
    x = torch.randn(LOTE, *entrada, dtype=next((p.dtype for p in modelo.parameters()), torch.float32))
    interp = torch.fx.Interpreter(gm, garbage_collect_values=False)
    try:
        with torch.no_grad():
            interp.run(x)
    except Exception as e:
        raise Recusa("o modelo não roda com um lote de %d amostras de forma %s: %s"
                     % (LOTE, "x".join(str(d) for d in entrada), str(e).split("\n")[0])) from None
    env, modulos = interp.env, dict(gm.named_modules())

    def dado(n):
        return isinstance(env.get(n), torch.Tensor)

    nos = list(gm.graph.nodes)
    ultimo_dado = [n for n in nos if n.op not in ("placeholder", "output") and dado(n)][-1:]

    total = int(np.prod(entrada))
    camadas = [{"class_name": "InputLayer", "config": {"batch_shape": [None, total]}}]
    conjuntos = {}
    forma = ("plana", total)        # a forma do lado do Keras: ("plana", N) ou ("seq", posições, canais)
    # para cada ativação do tensor do PyTorch (sem o lote), o índice dela na ordem da descrição
    ind = ind_entrada = np.arange(total).reshape(entrada)
    ultima = None                   # a última camada com pesos: {"saidas", "ativacao"}
    pendente = False                # há uma normalização à espera da camada seguinte
    final = None
    cabeca = None                   # o nó cujo valor é a ativação corrente

    def emite(tipo, **conf):
        camadas.append({"class_name": tipo, "config": conf})

    def nome_de(no):
        return no.target if no.target not in conjuntos else no.name     # o mesmo módulo chamado duas vezes

    def acerta_forma(alvo):
        nonlocal forma
        if alvo == forma:
            return
        if alvo[0] == "plana":
            emite("Flatten", data_format="channels_last")
        else:
            emite("Reshape", target_shape=list(alvo[1:]))
        forma = alvo

    def sequencia(no):
        """confere que a ativação corrente é uma sequência na ordem da descrição; devolve canais e posições"""
        nonlocal ind, ind_entrada
        canais, posicoes = ind.shape
        certa = canonica(canais, posicoes)
        if not np.array_equal(ind, certa):
            if ultima is not None:
                raise Recusa("%s: as ativações que chegam não estão posição por posição. Só a saída de um Conv1d, "
                             "ou a entrada da rede, serve de sequência a um Conv1d ou BatchNorm1d; depois de um Linear, "
                             "use view(N, posições, canais).permute(0, 2, 1)" % descreve(no, modulos))
            # ainda é a entrada da rede: a ordem dela na descrição passa a ser a que este nó lê
            troca = np.empty(ind.size, dtype=np.int64)
            troca[ind.ravel()] = certa.ravel()
            ind_entrada, ind = troca[ind_entrada], certa
        acerta_forma(("seq", posicoes, canais))
        return canais, posicoes

    for no in nos:
        if no.op == "placeholder":
            if dado(no):
                if cabeca is not None:
                    raise Recusa("o forward recebe mais de um tensor")
                cabeca = no
            continue
        if no.op == "output":
            if no.args[0] is not cabeca:
                raise Recusa("o forward tem de devolver um tensor só, o da última operação")
            continue
        if not dado(no):
            if tem_tensor(env.get(no)):         # um LSTM, um split: devolvem vários tensores
                raise Recusa("%s não é aceita; o exportador aceita %s" % (descreve(no, modulos), ACEITAS))
            continue                # x.size(0), x.shape: números que vão para um view
        lidos = [n for n in no.all_input_nodes if dado(n)]
        if no.op == "get_attr":
            raise Recusa("o forward usa o tensor %s direto (num F.linear, numa soma): só as camadas que são módulos, "
                         "como nn.Linear e nn.Conv1d, são lidas" % no.target)
        if lidos != [cabeca]:
            raise Recusa("a rede não é uma cadeia de camadas: %s lê %s"
                         % (descreve(no, modulos), " e ".join(n.name for n in lidos)))
        tipo, m = classifica(no, modulos)
        if tipo is None:
            raise Recusa("%s não é aceita; o exportador aceita %s" % (descreve(no, modulos), ACEITAS))
        if final:
            raise Recusa("%s depois do softmax: ele só é aceito no fim da rede" % descreve(no, modulos))

        if tipo == "linear":
            if ind.ndim != 1:
                raise Recusa("%s sobre uma sequência de forma %s: falta um flatten antes"
                             % (descreve(no, modulos), "x".join(str(d) for d in ind.shape)))
            acerta_forma(("plana", ind.size))
            nome = nome_de(no)
            kernel = np.empty((ind.size, m.out_features))       # o Keras guarda [entradas][saidas]
            kernel[ind] = numpy64(m.weight).T
            conjuntos[nome] = {"kernel": kernel,
                               "bias": numpy64(m.bias) if m.bias is not None else np.zeros(m.out_features)}
            emite("Dense", name=nome, units=m.out_features, activation="linear")
            forma, ind = ("plana", m.out_features), np.arange(m.out_features)
            ultima, pendente = {"saidas": m.out_features, "ativacao": "linear"}, False
        elif tipo == "conv":
            if ind.ndim != 2:
                raise Recusa("%s sobre um vetor: falta a dimensão dos canais (x.unsqueeze(1) para um canal só)"
                             % descreve(no, modulos))
            nucleo, passo = m.kernel_size[0], m.stride[0]
            if m.dilation[0] != 1 or m.groups != 1 or m.padding_mode != "zeros":
                raise Recusa("%s com dilatação, grupos ou preenchimento que não é de zeros" % descreve(no, modulos))
            if m.padding in ("valid", (0,)):
                preenche = "valid"
            elif m.padding in ("same", (nucleo // 2,)) and passo == 1 and nucleo % 2 == 1:
                preenche = "same"
            else:
                raise Recusa('%s com padding=%s e stride=%d: só sem preenchimento, ou com o "same" (núcleo // 2 de '
                             "cada lado, passo 1 e núcleo ímpar)" % (descreve(no, modulos), m.padding, passo))
            canais, posicoes = sequencia(no)
            nome = nome_de(no)
            conjuntos[nome] = {"kernel": numpy64(m.weight).transpose(2, 1, 0),     # [núcleo][canais][filtros]
                               "bias": numpy64(m.bias) if m.bias is not None else np.zeros(m.out_channels)}
            emite("Conv1D", name=nome, filters=m.out_channels, kernel_size=[nucleo], strides=[passo],
                  padding=preenche, dilation_rate=[1], activation="linear")
            saem = env[no].shape[2]
            forma, ind = ("seq", saem, m.out_channels), canonica(m.out_channels, saem)
            ultima, pendente = {"saidas": m.out_channels, "ativacao": "linear"}, False
        elif tipo == "norm":
            if m.running_mean is None:
                raise Recusa("%s sem as médias móveis (track_running_stats=False): na inferência ela ainda depende "
                             "do lote" % descreve(no, modulos))
            if ultima is None:
                raise Recusa("%s antes da primeira camada: a normalização da entrada não é dobrada; aplique-a aos "
                             "dados" % descreve(no, modulos))
            n = m.num_features
            p = {"gamma": numpy64(m.weight) if m.weight is not None else np.ones(n),
                 "beta": numpy64(m.bias) if m.bias is not None else np.zeros(n),
                 "moving_mean": numpy64(m.running_mean), "moving_variance": numpy64(m.running_var)}
            if ind.ndim == 2:
                sequencia(no)           # por canal, como no Keras
            elif ind.ndim == 1:
                acerta_forma(("plana", ind.size))
                for chave, v in p.items():      # por ativação: na ordem da descrição
                    p[chave] = np.empty(n)
                    p[chave][ind] = v
            else:
                raise Recusa("%s sobre um tensor de %d dimensões" % (descreve(no, modulos), ind.ndim + 1))
            if pendente:
                raise Recusa("%s: duas normalizações seguidas depois de uma ativação" % descreve(no, modulos))
            if ultima["ativacao"] == "linear":
                if n != ultima["saidas"]:       # entraria na camada anterior, que não tem um peso por ativação
                    raise Recusa("%s normaliza %d valores e a camada anterior tem %d saídas, sem ativação entre "
                                 "as duas: não há onde dobrar" % (descreve(no, modulos), n, ultima["saidas"]))
            else:
                pendente = True
            nome = nome_de(no)
            conjuntos[nome] = p
            emite("BatchNormalization", name=nome, epsilon=m.eps, center=True, scale=True)
        elif tipo in ("relu", "softmax", "log_softmax"):
            if ultima is None:
                raise Recusa("%s antes da primeira camada" % descreve(no, modulos))
            if pendente:
                raise Recusa("%s depois de uma normalização que vinha depois de outra ativação: não há onde dobrar "
                             "a normalização" % descreve(no, modulos))
            if tipo == "relu":
                if ultima["ativacao"] != "relu":            # duas ReLU seguidas são uma
                    emite("Activation", activation="relu")
                    ultima["ativacao"] = "relu"
            else:
                if [no] != ultimo_dado or ind.ndim != 1 or ultima["ativacao"] != "linear":
                    raise Recusa("%s: o softmax só é aceito como a última operação, sobre a saída sem ativação de "
                                 "um Linear" % descreve(no, modulos))
                emite("Activation", activation="softmax")
                ultima["ativacao"], final = "softmax", tipo
        elif tipo == "forma":
            # a mesma operação sobre os índices diz para onde foi cada ativação
            indices = torch.arange(LOTE * ind.size).reshape(LOTE, *ind.shape)

            def valor(n):
                return indices if n is cabeca else env[n]

            r = getattr(interp, no.op)(no.target, torch.fx.node.map_arg(no.args, valor),
                                       torch.fx.node.map_arg(no.kwargs, valor))
            passos = (torch.arange(LOTE) * ind.size).reshape(LOTE, *[1] * (r.dim() - 1))
            if r.shape[0] != LOTE or r[0].numel() != ind.size or not torch.equal(r, r[0] + passos):
                raise Recusa("%s mistura as amostras do lote: a primeira dimensão tem de continuar sendo o lote"
                             % descreve(no, modulos))
            ind = np.asarray(ind.ravel()[r[0].numpy()])
        else:
            if not torch.equal(env[no], env[cabeca]):
                raise Recusa("%s muda os valores na inferência" % descreve(no, modulos))
        assert tuple(env[no].shape[1:]) == ind.shape, "a forma seguida não é a do modelo em %s" % no.name
        cabeca = no

    if ultima is None:
        raise Recusa("a rede não tem nenhum Linear nem Conv1d")
    if pendente:
        raise Recusa("normalização depois da ativação da última camada: não há onde dobrar")
    return camadas, conjuntos, np.argsort(ind_entrada.ravel()), np.argsort(ind.ravel()), final


def avalia(rede, X, final):
    """a descrição em float de 64 bits: X é [amostras][entradas], na ordem da descrição"""
    a = X
    for c in rede["camadas"]:
        pre, posicoes, passo = c.get("preenche", 0), c.get("posicoes", 1), c.get("passo", 0)
        lidas = (posicoes - 1) * passo + c["entradas"] - 2 * pre
        a = np.pad(a[:, :lidas], ((0, 0), (pre, pre)))
        janelas = a[:, np.arange(posicoes)[:, None] * passo + np.arange(c["entradas"])]
        a = (janelas @ c["W"].T + c["b"]).reshape(len(X), -1)       # o viés por posição também cabe aqui
        if c["ativacao"] == "relu":
            a = np.maximum(a, 0)
        elif c["ativacao"] == "softmax":
            a = a - a.max(1, keepdims=True)
            a = a - np.log(np.exp(a).sum(1, keepdims=True))
            if final == "softmax":
                a = np.exp(a)
        else:
            assert c["ativacao"] == "linear", "ativação " + c["ativacao"]
    return a


def confere(modelo, rede, entrada, ordem_entrada, ordem_saida, final):
    """compara a descrição com o modelo em entradas sorteadas; devolve a maior diferença e a maior |saída|"""
    torch.manual_seed(2026)
    # de 0,1 a 1000: a rede pode esperar entradas normalizadas ou contagens cruas
    escala = torch.logspace(-1, 3, CONFERE, dtype=torch.float64).reshape(-1, *[1] * len(entrada))
    x = torch.randn(CONFERE, *entrada, dtype=torch.float64) * escala
    with torch.no_grad():
        try:
            y, tolerancia = copy.deepcopy(modelo).double()(x), TOLERANCIA
        except Exception:               # um forward que fixa o float de 32 bits
            x = x.float()
            y, x, tolerancia = modelo(x).double(), x.double(), TOLERANCIA_32
    y = y.reshape(CONFERE, -1).numpy()[:, ordem_saida]
    d = avalia(rede, x.reshape(CONFERE, -1).numpy()[:, ordem_entrada], final)
    if d.shape != y.shape:
        raise Recusa("a descrição tem %d saídas e o modelo %d" % (d.shape[1], y.shape[1]))
    diferenca = np.abs(d - y)
    if not (diferenca <= tolerancia * (1 + np.abs(y).max(1, keepdims=True))).all():
        raise Recusa("a descrição não reproduz o modelo: diferença de até %.3g em saídas de até %.3g, em %d "
                     "entradas sorteadas. Nada foi gravado; isto é um erro do exportador, ou uma operação do "
                     "forward que ele não viu" % (diferenca.max(), np.abs(y).max(), CONFERE))
    return diferenca.max(), np.abs(y).max()


def main():
    args = sys.argv[1:]
    if len(args) not in (3, 4):
        sys.exit(__doc__)
    alvo, arq_pesos, txt_entrada, arq_saida = args if len(args) == 4 else (args[0], None, args[1], args[2])
    try:
        entrada = tuple(int(v) for v in re.split("[x,]", txt_entrada))
    except ValueError:
        sys.exit("exporta_pytorch: a entrada é a forma de uma amostra, como 7 ou 2x32, e não %s" % txt_entrada)
    if len(entrada) not in (1, 2) or min(entrada) < 1:
        sys.exit("exporta_pytorch: entrada com %d dimensões; a rede recebe um vetor (7) ou uma sequência de "
                 "canais por posições (2x32)" % len(entrada))
    try:
        modelo = carrega(alvo, arq_pesos)
        camadas, conjuntos, ordem_entrada, ordem_saida, final = traduz(modelo, entrada)
        origem = alvo.replace("\\", "/").rsplit("/", 1)[-1]
        if arq_pesos:
            origem += " com " + arq_pesos.replace("\\", "/").rsplit("/", 1)[-1]
        rede, dobradas = exporta({"config": {"layers": camadas}}, lambda nome, tipo: conjuntos[nome], origem)
        diferenca, maior = confere(modelo, rede, entrada, ordem_entrada, ordem_saida, final)
    except (Recusa, AssertionError) as e:
        sys.exit("exporta_pytorch: %s" % (str(e) or "a rede tem uma forma que exporta_keras.exporta não aceita"))
    for chave, ordem in (("ordem_entrada", ordem_entrada), ("ordem_saida", ordem_saida)):
        if not np.array_equal(ordem, np.arange(len(ordem))):
            rede[chave] = ordem.tolist()
    grava(rede, dobradas, arq_saida)
    print("conferido contra o modelo em %d entradas sorteadas: diferença de até %.1e em saídas de até %.3g"
          % (CONFERE, diferenca, maior))
    if "ordem_entrada" in rede:
        print("ATENÇÃO: a entrada da rede exportada é a sequência posição por posição, e não o tensor de entrada "
              "achatado.\n         A amostra na ordem da descrição é x.reshape(-1)[ordem_entrada] (a chave está em "
              "%s);\n         os dados do quantizador têm de vir nessa ordem." % arq_saida)
    if "ordem_saida" in rede:
        print("ATENÇÃO: a saída da rede exportada é posição por posição: y.reshape(-1)[ordem_saida].")


if __name__ == "__main__":
    main()
