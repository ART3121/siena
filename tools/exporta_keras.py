"""Exporta uma rede Keras para a descrição da rede.

Uso:  python3 tools/exporta_keras.py MODELO.json PESOS.h5 SAIDA.json
      python3 tools/exporta_keras.py MODELO.keras SAIDA.json

A primeira forma lê a arquitetura e os pesos em arquivos separados (Keras 2);
a segunda, o arquivo único do Keras 3. Precisa de h5py e numpy, e não do
Keras: lê os arquivos direto. Sem instalar nada no sistema:

    uv run --no-project --python 3.12 --with h5py --with numpy \
        python tools/exporta_keras.py ...

(o h5py não tem pacote pronto para o Python 3.15 do sistema)

Camadas aceitas:
  Dense
  Conv1D              canais por último, sem dilatação; preenchimento "valid",
                      ou "same" com passo 1 e núcleo ímpar
  Activation          vira a ativação da camada anterior
  BatchNormalization  some da rede: é dobrada nos pesos e no viés de uma
                      vizinha (ver abaixo)
  Reshape, Flatten    só mudam a forma; a ordem das ativações é a mesma
                      (posição por posição, com os canais juntos)
  Dropout             não existe na inferência

A normalização em lote é y = escala * z + desvio em cada canal, com
escala = gamma / raiz(variância + epsilon) e desvio = beta - média * escala.
  - Logo depois de uma camada sem ativação, entra nela: W e o viés são
    multiplicados pela escala, e o desvio soma no viés.
  - Depois da ativação, entra na camada seguinte: cada peso é multiplicado
    pela escala do canal que ele lê, e o viés ganha a soma dos pesos vezes o
    desvio. Se a seguinte é uma Conv1D com preenchimento, a janela das pontas
    tem menos termos, e o viés passa a ser um por posição
    ("vies_por_posicao"): o preenchimento do Keras é zero depois da
    normalização, e não leva o desvio.
As duas dobras são exatas em ponto flutuante, a menos do arredondamento.

A descrição guarda os pesos em ponto flutuante, como o treino os deixou: a
passagem para ponto fixo é outra etapa.

Formato da saída (provisório, o contrato ainda não foi escrito):
  {"origem": ..., "entradas": N,
   "camadas": [{"nome", "tipo": "densa" ou "conv1d", "entradas", "saidas",
                "ativacao", "pesos": [saidas][entradas], "vies": [saidas]}]}
Na conv1d, "entradas" é a janela (núcleo x canais), "posicoes" e "passo"
dizem como ela anda (o passo em ativações), "preenche" é o número de
ativações nulas de cada lado, e com "vies_por_posicao" o viés é
[posicoes][saidas].
"""
import io
import json
import sys
import zipfile

import numpy as np

# o h5py é importado só por quem abre arquivo do Keras: exporta_pytorch.py usa exporta() e grava() sem ele


def acha_pesos(h5, nome):
    """os conjuntos da camada `nome` (kernel, bias, gamma, ...), onde quer que o Keras os tenha posto"""
    import h5py

    achados = {}

    def visita(caminho, obj):
        if isinstance(obj, h5py.Dataset) and ("/" + caminho + "/").find("/" + nome + "/") >= 0:
            achados[caminho.rsplit("/", 1)[-1].split(":")[0]] = obj[()].astype(np.float64)

    h5.visititems(visita)
    return achados


# a ordem das variáveis de cada camada no arquivo do Keras 3 (layers/NOME/vars/N)
ORDEM_KERAS3 = {
    "Dense": ("kernel", "bias"),
    "Conv1D": ("kernel", "bias"),
    "BatchNormalization": ("gamma", "beta", "moving_mean", "moving_variance"),
}


def acha_pesos_keras3(h5, nome, tipo):
    grupo = h5["layers/%s/vars" % nome]
    nomes = ORDEM_KERAS3[tipo]
    assert len(grupo) == len(nomes), "%s: esperava %d variáveis, há %d" % (nome, len(nomes), len(grupo))
    return {n: grupo[str(i)][()].astype(np.float64) for i, n in enumerate(nomes)}


def abre(argumentos):
    """devolve a configuração do modelo, uma função pesos(nome, tipo), a origem e o arquivo de saída"""
    import h5py

    if len(argumentos) == 2:
        arq, saida = argumentos
        z = zipfile.ZipFile(arq)
        modelo = json.loads(z.read("config.json"))
        h5 = h5py.File(io.BytesIO(z.read("model.weights.h5")), "r")
        return modelo, lambda nome, tipo: acha_pesos_keras3(h5, nome, tipo), arq.replace("\\", "/").rsplit("/", 1)[-1], saida
    arq_modelo, arq_pesos, saida = argumentos
    modelo = json.load(open(arq_modelo, encoding="utf-8"))
    h5 = h5py.File(arq_pesos, "r")
    origem = arq_modelo.rsplit("/", 1)[-1] + " com " + arq_pesos.rsplit("/", 1)[-1]
    return modelo, lambda nome, tipo: acha_pesos(h5, nome), origem, saida


def um(v):
    """o Keras guarda núcleo, passo e dilatação da Conv1D como lista de um número"""
    return v[0] if isinstance(v, (list, tuple)) else v


def exporta(modelo, pesos, origem):
    """a descrição da rede, com os pesos em numpy ("W" e "b"), e quantas normalizações foram dobradas"""
    rede = {"origem": origem, "entradas": None, "camadas": []}
    forma = None        # ("plana", N) ou ("seq", posições, canais)
    pendente = None     # (escala, desvio) de uma normalização à espera da camada seguinte
    dobradas = 0

    for camada in modelo["config"]["layers"]:
        tipo, conf = camada["class_name"], camada["config"]
        if tipo == "InputLayer":
            dims = (conf.get("batch_shape") or conf["batch_input_shape"])[1:]
            assert len(dims) in (1, 2), "entrada com %d dimensões" % len(dims)
            forma = ("plana", dims[0]) if len(dims) == 1 else ("seq", dims[0], dims[1])
            rede["entradas"] = int(np.prod(dims))
        elif tipo == "Reshape":
            alvo = conf["target_shape"]
            assert len(alvo) in (1, 2) and int(np.prod(alvo)) == int(np.prod(forma[1:]))
            assert pendente is None or alvo[-1] == len(pendente[0]), "Reshape troca os canais de uma normalização"
            forma = ("plana", alvo[0]) if len(alvo) == 1 else ("seq", alvo[0], alvo[1])
        elif tipo == "Flatten":
            assert conf.get("data_format", "channels_last") == "channels_last"
            forma = ("plana", int(np.prod(forma[1:])))
        elif tipo == "Dense":
            assert forma[0] == "plana", "Dense sobre uma sequência: falta um Flatten"
            p = pesos(conf["name"], tipo)
            # o Keras guarda o kernel como [entradas][saidas]
            assert p["kernel"].shape == (forma[1], conf["units"]) and p["bias"].shape[0] == conf["units"]
            W, b = p["kernel"].T, p["bias"]
            if pendente is not None:
                escala, desvio = pendente
                vezes = W.shape[1] // len(escala)
                assert vezes * len(escala) == W.shape[1]
                b = b + W @ np.tile(desvio, vezes)
                W = W * np.tile(escala, vezes)
                pendente, dobradas = None, dobradas + 1
            rede["camadas"].append({
                "nome": conf["name"],
                "tipo": "densa",
                "entradas": int(W.shape[1]),
                "saidas": int(W.shape[0]),
                "ativacao": conf["activation"],
                "W": W,
                "b": b,
            })
            forma = ("plana", conf["units"])
        elif tipo == "Conv1D":
            assert forma[0] == "seq", "Conv1D sobre uma entrada sem canais: falta um Reshape"
            _, posicoes, canais = forma
            nucleo, passo = um(conf["kernel_size"]), um(conf["strides"])
            assert um(conf.get("dilation_rate", 1)) == 1, "Conv1D com dilatação"
            assert conf.get("data_format", "channels_last") == "channels_last"
            p = pesos(conf["name"], tipo)
            assert p["kernel"].shape == (nucleo, canais, conf["filters"])
            # o Keras guarda o kernel como [núcleo][canais][filtros]; a janela é posição por posição
            W = p["kernel"].transpose(2, 0, 1).reshape(conf["filters"], nucleo * canais)
            b = p["bias"]
            if conf["padding"] == "same":
                assert passo == 1 and nucleo % 2 == 1, 'preenchimento "same" só com passo 1 e núcleo ímpar'
                pre, saem = nucleo // 2, posicoes
            else:
                assert conf["padding"] == "valid", "preenchimento " + conf["padding"]
                pre, saem = 0, (posicoes - nucleo) // passo + 1
            por_posicao = False
            if pendente is not None:
                escala, desvio = pendente
                assert len(escala) == canais
                if pre:
                    # só os termos da janela que caem dentro da sequência levam o desvio
                    b_pos = []
                    for q in range(saem):
                        dentro = np.repeat([0 <= q * passo + n - pre < posicoes for n in range(nucleo)], canais)
                        b_pos.append(b + W[:, dentro] @ np.tile(desvio, nucleo)[dentro])
                    b, por_posicao = np.array(b_pos), True
                else:
                    b = b + W @ np.tile(desvio, nucleo)
                W = W * np.tile(escala, nucleo)
                pendente, dobradas = None, dobradas + 1
            rede["camadas"].append({
                "nome": conf["name"],
                "tipo": "conv1d",
                "entradas": nucleo * canais,
                "saidas": int(conf["filters"]),
                "posicoes": int(saem),
                "passo": passo * canais,
                "ativacao": conf["activation"],
                "W": W,
                "b": b,
            })
            if pre:
                rede["camadas"][-1]["preenche"] = pre * canais
            if por_posicao:
                rede["camadas"][-1]["vies_por_posicao"] = True
            forma = ("seq", saem, conf["filters"])
        elif tipo == "Activation":
            assert pendente is None, "ativação depois de uma normalização que vinha depois de outra ativação"
            rede["camadas"][-1]["ativacao"] = conf["activation"]
        elif tipo == "BatchNormalization":
            assert pendente is None, "duas normalizações seguidas"
            assert conf.get("center", True) and conf.get("scale", True)
            p = pesos(conf["name"], tipo)
            escala = p["gamma"] / np.sqrt(p["moving_variance"] + conf["epsilon"])
            desvio = p["beta"] - p["moving_mean"] * escala
            assert len(escala) == forma[-1], "normalização fora do eixo dos canais"
            anterior = rede["camadas"][-1]
            if anterior["ativacao"] == "linear":
                # y = escala * (W x + b - média) + beta
                anterior["W"] = anterior["W"] * escala[:, None]
                anterior["b"] = (anterior["b"] - p["moving_mean"]) * escala + p["beta"]
                dobradas += 1
            else:
                pendente = (escala, desvio)
        elif tipo == "Dropout":
            pass
        else:
            sys.exit("camada não suportada: " + tipo)

    assert pendente is None, "normalização depois da ativação da última camada: não há onde dobrar"
    return rede, dobradas


def grava(rede, dobradas, arq_saida):
    """imprime o resumo de cada camada e grava a descrição que exporta() devolveu ("W" e "b" viram listas)"""
    total = produtos = 0
    for c in rede["camadas"]:
        W = c.pop("W")
        c["pesos"] = W.tolist()
        c["vies"] = c.pop("b").tolist()
        n = W.size + W.shape[0]
        total += n
        produtos += c.get("posicoes", 1) * W.size
        print("%-16s %3d -> %-3d %-8s %5d parâmetros, %4.1f%% de pesos nulos, |peso| máximo %.3f%s"
              % (c["nome"], c["entradas"], c["saidas"], c["ativacao"], n,
                 100.0 * (W == 0).sum() / W.size, np.abs(W).max(),
                 "" if c["tipo"] == "densa" else "; %d posições, passo %d%s%s" % (
                     c["posicoes"], c["passo"],
                     ", %d ativações nulas de cada lado" % c["preenche"] if c.get("preenche") else "",
                     ", viés por posição" if c.get("vies_por_posicao") else "")))
    json.dump(rede, open(arq_saida, "w", encoding="utf-8"))
    print("total: %d parâmetros, %d multiplicações por inferência%s"
          % (total, produtos, ", %d normalizações em lote dobradas" % dobradas if dobradas else ""))


def main():
    modelo, pesos, origem, arq_saida = abre(sys.argv[1:])
    rede, dobradas = exporta(modelo, pesos, origem)
    grava(rede, dobradas, arq_saida)


if __name__ == "__main__":
    main()
