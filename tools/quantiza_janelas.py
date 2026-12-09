"""Passa para ponto fixo uma rede de regressão sobre janelas de amostras e grava PASTA/rede_fixa.json.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with numpy python tools/quantiza_janelas.py PASTA [FW FA]
        [--palavra P] [--saida DESTINO]

Lê PASTA/rede.json (de exporta_keras.py) e PASTA/janelas.json, que traz
janelas de verdade na unidade em que a rede foi treinada:

    {"origem": ..., "janelas": [[amostra, ...], ...]}

FW são os bits de fração dos pesos e FA os das ativações, entradas
inclusive. Sem os dois, o script imprime a grade de erro contra o float e
usa FW_PADRAO e FA_PADRAO.

Com --palavra P, os pesos têm P bits em todas as camadas e a fração de cada
camada é P menos os bits inteiros que o maior peso dela pede (escala por
camada): a camada de pesos pequenos ganha os bits que o FW único deixava sem
uso. FW deixa de valer; o deslocamento de cada camada passa a ser a fração
dela, e a NPU gera o deslocador por camada. Com --saida, rede_fixa.json vai
para DESTINO em vez de PASTA.

Feito para a CNN de referência (networks/tile_cnn), que recebe 7 amostras do
ADC sem o pedestal e devolve a amplitude. O que o script supõe sobre as
entradas está nas constantes abaixo, e é o que precisa ser revisto quando
houver dados com pulsos:

  ENTRADA_BITS  a entrada é um inteiro com sinal de 12 bits (de -2048 a 2047
                contagens do ADC), a mesma faixa que o porte da rede para o
                SAPHO aceita
  AMPLITUDE     os pulsos sintéticos vão de 0 a 1023 contagens
  FORMA         a forma do pulso nos 7 pontos da janela. É aproximada e foi
                escrita de memória: serve para as ativações terem valores do
                tamanho certo, e não é dado do TileCal.

Três grupos de janelas:

  ruido    as de PASTA/janelas.json
  pulsos   sintéticas: amplitude sorteada vezes FORMA, mais ruído gaussiano
           com o desvio medido nas janelas de ruído
  fora     os dois cantos (tudo no máximo, tudo no mínimo) e amostras
           sorteadas na faixa inteira da entrada: não parecem pulso nenhum, e
           estão aqui para a saturação acontecer no teste do hardware

Os vetores de teste são gravados intercalados (um fora, um ruido, três
pulsos), para os primeiros N já terem os três grupos.

Os bits inteiros de cada camada vêm da faixa medida em ruido e pulsos. No
grupo fora as ativações saturam, e a saída em ponto fixo não segue o float:
o que se confere ali é só o hardware contra este modelo, bit a bit.

rede_fixa.json tem o formato de quantiza_rede.py, e os vetores de teste
ficam na chave "jatos", que é o nome que o resto do projeto lê. A mais:
  "grupos"        de que grupo é cada vetor de teste
  "saida_float"   a saída da rede em float para cada vetor, na unidade da rede
"""
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
from siena.reference import ativacoes_lidas, camada as passa_camada  # noqa: E402

ENTRADA_BITS = 12
AMPLITUDE = 1023.0
FORMA = [0.0, 0.0172, 0.4524, 1.0, 0.5633, 0.1493, 0.0424]

MEIO_BIT = 1                  # 0 para ver o erro sem o arredondamento dobrado no viés
FW_PADRAO, FA_PADRAO = 14, 6
GRADE_FW, GRADE_FA = [8, 10, 12, 14, 16], [2, 4, 6, 8, 10]
AMOSTRA = 20_000              # pulsos sintéticos usados para medir as faixas e o erro
TESTE = (20, 60, 20)          # vetores de teste gravados: ruido, pulsos, fora


def carrega_rede(arq):
    rede = json.load(open(arq, encoding="utf-8"))
    for c in rede["camadas"]:
        c["W"] = np.array(c["pesos"], dtype=np.float64)
        c["b"] = np.array(c["vies"], dtype=np.float64)
        c["lidas"] = ativacoes_lidas(c)
    return rede


def janelas(a, c):
    """as entradas de cada posição da camada, [vetores, posições, entradas], com o preenchimento"""
    pre = c.get("preenche", 0)
    a = np.pad(a[:, :c["lidas"]], ((0, 0), (pre, pre)))
    idx = np.arange(c.get("posicoes", 1))[:, None] * c.get("passo", 0) + np.arange(c["entradas"])
    return a[:, idx]


def passa_float(rede, X):
    """a saída de cada camada"""
    saidas, a = [], X
    for c in rede["camadas"]:
        a = (janelas(a, c) @ c["W"].T + c["b"]).reshape(len(a), -1)
        if c["ativacao"] == "relu":
            a = np.maximum(a, 0)
        else:
            assert c["ativacao"] == "linear", "ativação " + c["ativacao"]
        saidas.append(a)
    return saidas


def bits_inteiros(maximo):
    """bits à esquerda da vírgula, com o de sinal, para caber |valor| <= maximo"""
    return max(1, math.floor(math.log2(maximo)) + 2) if maximo > 0 else 1


def satura(v, bits):
    lim = (1 << (bits - 1)) - 1
    return np.clip(v, -lim - 1, lim)


def por_camada(FW, n):
    """FW como lista, uma fração por camada"""
    return list(FW) if isinstance(FW, (list, tuple)) else [FW] * n


def quantiza(rede, FW, FA):
    """os pesos em inteiros, com FW bits de fração, e os vieses na escala do acumulador

    Cada viés leva meio bit do deslocamento (2^(FW - 1)): o hardware corta os
    bits de baixo, e com isso o corte vira arredondamento para o mais próximo,
    sem custo no circuito. Sem ele o erro de cada camada tem sempre o mesmo
    sinal e se acumula até a saída.
    """
    fw = por_camada(FW, len(rede["camadas"]))
    Wq = [np.rint(c["W"] * 2.0 ** f).astype(np.int64) for c, f in zip(rede["camadas"], fw)]
    bq = [np.rint(c["b"] * 2.0 ** (FA + f)).astype(np.int64) + (MEIO_BIT << (f - 1))
          for c, f in zip(rede["camadas"], fw)]
    return Wq, bq


def entrada_fixa(X, FA):
    return satura(np.rint(X * 2.0 ** FA).astype(np.int64), ENTRADA_BITS + FA)


def passa_fixo(rede, Xq, Wq, bq, FW, FA, ia):
    """a rede em inteiros de 64 bits, com a aritmética de densa.py; devolve a saída em inteiros"""
    a = Xq
    fw = por_camada(FW, len(rede["camadas"]))
    for l, c in enumerate(rede["camadas"]):
        acc = (janelas(a, c) @ Wq[l].T + bq[l]).reshape(len(a), -1) >> fw[l]
        if c["ativacao"] == "relu":
            acc = np.maximum(acc, 0)
        a = satura(acc, ia[l + 1] + FA)
    return a


def main():
    args, opcoes = [], {}
    resto = sys.argv[1:]
    while resto:
        a = resto.pop(0)
        if a in ("--palavra", "--saida"):
            opcoes[a] = resto.pop(0)
        else:
            args.append(a)
    sys.argv = [sys.argv[0]] + args
    pasta = pathlib.Path(sys.argv[1])
    destino = pathlib.Path(opcoes.get("--saida", pasta))
    rede = carrega_rede(pasta / "rede.json")
    reais = json.load(open(pasta / "janelas.json", encoding="utf-8"))
    ruido = np.array(reais["janelas"], dtype=np.float64)
    n_ent = rede["entradas"]
    assert ruido.shape[1] == n_ent == len(FORMA)

    rng = np.random.default_rng(2026)
    sigma = ruido.std()
    pulsos = rng.uniform(0, AMPLITUDE, (AMOSTRA, 1)) * np.array(FORMA) + rng.normal(0, sigma, (AMOSTRA, n_ent))
    lim = 2.0 ** (ENTRADA_BITS - 1)
    fora = np.vstack([np.full((1, n_ent), lim - 1), np.full((1, n_ent), -lim),
                      rng.uniform(-lim, lim, (TESTE[2] - 2, n_ent))])

    # as faixas, medidas no que parece entrada de verdade
    medida = np.vstack([ruido, pulsos])
    saidas = passa_float(rede, medida)
    ia = [ENTRADA_BITS] + [bits_inteiros(np.abs(s).max()) for s in saidas]
    iw = [bits_inteiros(np.abs(c["W"]).max()) for c in rede["camadas"]]
    print("%d janelas de ruído (desvio %.3f) e %d pulsos sintéticos de 0 a %d" % (len(ruido), sigma, AMOSTRA, AMPLITUDE))
    print("  %-12s %12s %8s %8s" % ("camada", "|saída| máx", "inteiros", "peso"))
    print("  %-12s %12.1f %8d" % ("entrada", np.abs(medida).max(), ia[0]))
    for c, s, I, Iw in zip(rede["camadas"], saidas, ia[1:], iw):
        print("  %-12s %12.1f %8d %8d" % (c["nome"], np.abs(s).max(), I, Iw))

    def erro(FW, FA, X):
        Wq, bq = quantiza(rede, FW, FA)
        y = passa_fixo(rede, entrada_fixa(X, FA), Wq, bq, FW, FA, ia) / 2.0 ** FA
        return np.abs(y - passa_float(rede, X)[-1])

    if "--palavra" in opcoes:
        FA = int(sys.argv[3]) if len(sys.argv) > 3 else FA_PADRAO
        FW = [int(opcoes["--palavra"]) - i for i in iw]
        print("\npesos de %s bits, fração por camada: %s" % (opcoes["--palavra"], FW))
    elif len(sys.argv) > 3:
        FW, FA = int(sys.argv[2]), int(sys.argv[3])
    else:
        FW, FA = FW_PADRAO, FA_PADRAO
        print("\n|fixo - float| na saída, em contagens do ADC, nos pulsos sintéticos: média e máximo")
        print("  %4s " % "FW" + "".join("%20s" % ("FA = %d" % f) for f in GRADE_FA))
        for w in GRADE_FW:
            print("  %4d " % w + "".join("%20s" % ("%.4f  %.4f" % (e.mean(), e.max()))
                                           for e in (erro(w, f, pulsos) for f in GRADE_FA)))

    # os vetores de teste e a conferência contra densa.py
    teste = np.vstack([ruido[:TESTE[0]], pulsos[:TESTE[1]], fora])
    grupos = ["ruido"] * min(TESTE[0], len(ruido)) + ["pulsos"] * TESTE[1] + ["fora"] * len(fora)
    # intercalados: quem usa só os primeiros vetores (--jatos N) ainda pega os três grupos
    filas = {g: [i for i, gi in enumerate(grupos) if gi == g] for g in ("fora", "ruido", "pulsos")}
    ordem = []
    while any(filas.values()):
        for g, quantos in (("fora", 1), ("ruido", 1), ("pulsos", 3)):
            ordem += filas[g][:quantos]
            filas[g] = filas[g][quantos:]
    teste, grupos = teste[ordem], [grupos[i] for i in ordem]
    Wq, bq = quantiza(rede, FW, FA)
    xq = entrada_fixa(teste, FA)
    yq = passa_fixo(rede, xq, Wq, bq, FW, FA, ia)

    camadas = []
    fw = por_camada(FW, len(rede["camadas"]))
    for l, c in enumerate(rede["camadas"]):
        bits_e, bits_w = ia[l] + FA, iw[l] + fw[l]
        camadas.append({
            "nome": c["nome"],
            "entradas": c["entradas"],
            "saidas": c["saidas"],
            "bits_entrada": bits_e,
            "bits_peso": bits_w,
            "bits_saida": ia[l + 1] + FA,
            "bits_acc": bits_e + bits_w + math.ceil(math.log2(c["entradas"])) + 1,
            "desloca": fw[l],
            "relu": c["ativacao"] == "relu",
            "pesos": Wq[l].tolist(),
            "vies": bq[l].tolist(),
        })
        if c.get("posicoes", 1) > 1:
            camadas[-1].update(posicoes=c["posicoes"], passo=c["passo"])
        for chave in ("preenche", "vies_por_posicao"):
            if c.get(chave):
                camadas[-1][chave] = c[chave]

    diferentes = 0
    for x, y in zip(xq.tolist(), yq.tolist()):
        a = x
        for c in camadas:
            a = passa_camada(a, c)
        diferentes += a != y
    assert diferentes == 0, "numpy e densa.py discordam em %d vetores" % diferentes

    e_ruido, e_pulsos = erro(FW, FA, ruido), erro(FW, FA, pulsos)
    json.dump({
        "origem": rede["origem"] + ", janelas de " + reais["origem"],
        "fracao_pesos": FW,
        "fracao_ativacoes": FA,
        "camadas": camadas,
        "jatos": xq.tolist(),
        "grupos": grupos,
        "saida_float": passa_float(rede, teste)[-1].ravel().tolist(),
    }, open(destino / "rede_fixa.json", "w", encoding="utf-8"))

    print("\ngravado %s: %s bits de fração nos pesos, %d nas ativações" % (destino / "rede_fixa.json", FW, FA))
    print("  |fixo - float| na saída, em contagens: ruído média %.4f máx %.4f; pulsos média %.4f máx %.4f"
          % (e_ruido.mean(), e_ruido.max(), e_pulsos.mean(), e_pulsos.max()))
    print("  %d vetores de teste (%s), iguais em numpy e em densa.py"
          % (len(teste), ", ".join("%d %s" % (grupos.count(g), g) for g in ("ruido", "pulsos", "fora"))))
    print("  %-12s %8s %6s %6s %6s %8s" % ("camada", "entrada", "peso", "saída", "acc", "desloca"))
    for c in camadas:
        print("  %-12s %8d %6d %6d %6d %8d" % (c["nome"], c["bits_entrada"], c["bits_peso"],
                                               c["bits_saida"], c["bits_acc"], c["desloca"]))


if __name__ == "__main__":
    main()
