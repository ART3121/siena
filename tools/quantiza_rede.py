"""Passa uma rede de jet tagging para ponto fixo e grava PASTA/rede_fixa.json.

Uso, da raiz do projeto (sem PASTA, networks/jet_tagger):

    uv run --no-project --python 3.12 --with pyarrow --with numpy \\
        python tools/quantiza_rede.py [PASTA [FW FA]]

Lê PASTA/rede.json. A configuração é a da grade de analisa_bits.py: FW bits
de fração nos pesos e FA nas ativações (sem os argumentos, 10 e 4), com as
entradas normalizadas (média 0 e desvio 1). Os bits inteiros vêm da faixa de
cada sinal em AMOSTRA jatos.

Uma rede com "dados" no rede.json (as de treina_conv.py) traz o caminho das
suas entradas, já preparadas, e a ordem das classes. Para as outras, o que a
rede espera é descoberto nos dados: entradas cruas ou normalizadas,
e a ordem das classes nas saídas, pela combinação de maior acurácia em
float. A rede de entradas cruas tem a normalização dobrada na primeira
camada.

rede_fixa.json só tem inteiros, e é o que gera_vetores.py lê (sem numpy):
  "camadas": por camada, as larguras (entrada, peso, saída, acumulador), o
             deslocamento, se tem ReLU, os pesos [saidas][entradas] e o viés
             na escala do acumulador; na conv1D, "entradas" é a janela
             (núcleo x canais), e "posicoes" e "passo" dizem como ela anda
  "jatos":   JATOS entradas de teste, já normalizadas e em inteiros
  "classes": a classe de cada jato de teste
"""
import itertools
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
sys.path.insert(1, str(pathlib.Path(__file__).resolve().parent.parent / "experiments"))   # analisa_*, until siena prepare
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
from analisa_bits import dobra, passa_fixo, quantiza  # noqa: E402
from analisa_dados import bits_inteiros, carrega, carrega_rede, passa_float  # noqa: E402

FW = 10            # bits de fração dos pesos, se não vierem na linha de comando
FA = 4             # bits de fração das ativações, idem
AMOSTRA = 100_000  # jatos usados para medir as faixas e a acurácia
JATOS = 100        # jatos de teste gravados



def main():
    pasta = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else REDES / "jet_tagger"
    saida = pasta / "rede_fixa.json"
    rede = carrega_rede(pasta / "rede.json")
    proprios = "dados" in rede
    if proprios:
        d = np.load(RAIZ / rede["dados"])
        X, classe = d["X"].astype(np.float64), d["classe"]
        media, desvio = 0.0, 1.0
    else:
        X, classe, _ = carrega(pasta / "rede.json")
        media, desvio = X.mean(0), X.std(0)
    FW_, FA_ = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (FW, FA)
    origem = rede["origem"]

    idx = np.random.default_rng(2026).permutation(len(X))[:AMOSTRA]
    Xn, cn = (X[idx] - media) / desvio, classe[idx]

    # o que a rede espera: a preparação e a ordem das classes de maior acurácia
    melhor = (1, True, tuple(rede["classes"])) if proprios else (0, None, None)
    for normalizada, Xp in ((False, X[idx]), (True, Xn)):
        escolha = passa_float(rede, Xp)[-1].argmax(1)
        for ordem in () if proprios else itertools.permutations("gqtwz"):
            ac = (np.array(ordem)[escolha] == cn).mean()
            if ac > melhor[0]:
                melhor = (ac, normalizada, ordem)
    _, normalizada, ordem = melhor
    ORDEM = np.array(ordem)
    if not normalizada:
        rede = dobra(rede, media, desvio)
        origem += ", normalização dobrada na primeira camada"
    n = len(rede["camadas"])

    saidas = passa_float(rede, Xn)
    ia = [bits_inteiros(np.abs(Xn).max())] + [bits_inteiros(np.abs(s).max()) for s in saidas]
    iw = [bits_inteiros(np.abs(c["W"]).max()) for c in rede["camadas"]]
    fa, fw = [FA_] * (n + 1), [FW_] * n

    y = passa_fixo(rede, Xn, fa, fw, ia)
    ac_float = (ORDEM[saidas[-1].argmax(1)] == cn).mean()
    ac_fixo = (ORDEM[y.argmax(1)] == cn).mean()
    igual = (y.argmax(1) == saidas[-1].argmax(1)).mean()

    xq, Wq, bq = quantiza(rede, Xn[:JATOS], fa, fw, ia)
    camadas = []
    for l, c in enumerate(rede["camadas"]):
        entradas = c["W"].shape[1]
        bits_e, bits_w = ia[l] + fa[l], iw[l] + fw[l]
        camadas.append({
            "nome": c["nome"],
            "entradas": entradas,
            "saidas": c["W"].shape[0],
            "bits_entrada": bits_e,
            "bits_peso": bits_w,
            "bits_saida": ia[l + 1] + fa[l + 1],
            "bits_acc": bits_e + bits_w + math.ceil(math.log2(entradas)) + 1,
            "desloca": fa[l] + fw[l] - fa[l + 1],
            "relu": c["ativacao"] == "relu",
            "pesos": Wq[l].tolist(),
            "vies": bq[l].tolist(),
        })
        if c.get("posicoes", 1) > 1:
            camadas[-1].update(posicoes=c["posicoes"], passo=c["passo"])
    json.dump({
        "origem": origem,
        "fracao_pesos": FW_,
        "fracao_ativacoes": FA_,
        "ordem_saidas": list(ORDEM),
        "camadas": camadas,
        "jatos": xq.tolist(),
        "classes": cn[:JATOS].tolist(),
    }, open(saida, "w"))

    print("gravado %s" % saida)
    print("  entradas %s, saídas na ordem %s; %d bits de fração nos pesos, %d nas ativações"
          % ("normalizadas" if normalizada else "cruas (normalização dobrada)", " ".join(ordem), FW_, FA_))
    print("  %d jatos: acurácia %.4f em float, %.4f em ponto fixo, %.2f%% das escolhas iguais"
          % (len(idx), ac_float, ac_fixo, 100 * igual))
    print("  %-16s %8s %6s %6s %6s %8s" % ("camada", "entrada", "peso", "saída", "acc", "desloca"))
    for c in camadas:
        print("  %-16s %8d %6d %6d %6d %8d" % (c["nome"], c["bits_entrada"], c["bits_peso"],
                                               c["bits_saida"], c["bits_acc"], c["desloca"]))


if __name__ == "__main__":
    main()
