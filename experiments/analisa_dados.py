"""Análise da rede de jet tagging sobre os dados.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with pyarrow --with numpy \\
        python experiments/analisa_dados.py

1. A rede em ponto flutuante: que preparação das entradas e que ordem das
   classes o modelo espera (a que dá a maior acurácia), e a acurácia.
2. A faixa de cada camada: quantos bits inteiros cada uma precisa.
3. A rede em ponto fixo: a acurácia e a concordância com o float para cada
   número de bits de fração.
4. A conta em numpy conferida contra siena/reference.py, bit a bit.
"""
import itertools
import json
import math
import pathlib
import sys

import numpy as np
import pyarrow.parquet as pq

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
from siena.reference import densa  # noqa: E402
DADOS = REDES / "jet_tagger/dados/hls4ml_lhc_jets_hlf.pq"
REDE = REDES / "jet_tagger/rede.json"

AMOSTRA = 100_000     # jatos usados nas medidas (sorteados com semente fixa)
CONFERE = 200         # jatos passados também por densa.py
FRACOES = [2, 3, 4, 5, 6, 7, 8, 10, 12]


def carrega(arq_rede=REDE):
    t = pq.read_table(DADOS)
    nomes = t.schema.names[:-1]
    X = np.column_stack([t.column(n).to_numpy().astype(np.float64) for n in nomes])
    classe = np.array(t.column("class").to_pylist())
    return X, classe, carrega_rede(arq_rede)


def carrega_rede(arq_rede=REDE):
    rede = json.load(open(arq_rede))
    for c in rede["camadas"]:
        c["W"] = np.array(c["pesos"])
        c["b"] = np.array(c["vies"])
    return rede


def janelas(a, c):
    """as entradas de cada posição da camada: [jatos, posições, entradas] (a densa tem uma posição)"""
    idx = np.arange(c.get("posicoes", 1))[:, None] * c.get("passo", 0) + np.arange(c["W"].shape[1])
    return a[:, idx]


def passa_float(rede, X):
    """devolve a saída de cada camada, antes da softmax na última"""
    saidas, a = [], X
    for c in rede["camadas"]:
        a = (janelas(a, c) @ c["W"].T + c["b"]).reshape(len(a), -1)
        if c["ativacao"] == "relu":
            a = np.maximum(a, 0)
        saidas.append(a)
    return saidas


def bits_inteiros(maximo):
    """bits à esquerda da vírgula, com o de sinal, para caber |valor| <= maximo"""
    return max(1, math.floor(math.log2(maximo)) + 2) if maximo > 0 else 1


def satura(v, bits):
    lim = (1 << (bits - 1)) - 1
    return np.clip(v, -lim - 1, lim)


def passa_fixo(rede, X, F, inteiros_x, inteiros):
    """a rede em inteiros de 64 bits, com F bits de fração em entradas, pesos e saídas

    A mesma aritmética de densa.py: viés na escala do acumulador (2F bits de
    fração), deslocamento de F bits com sinal, ReLU, saturação.
    """
    a = satura(np.rint(X * (1 << F)).astype(np.int64), inteiros_x + F)
    for c, I in zip(rede["camadas"], inteiros):
        Wq = np.rint(c["W"] * (1 << F)).astype(np.int64)
        bq = np.rint(c["b"] * (1 << (2 * F))).astype(np.int64)
        acc = (a @ Wq.T + bq) >> F
        if c["ativacao"] == "relu":
            acc = np.maximum(acc, 0)
        a = satura(acc, I + F)
    return a


def main():
    X, classe, rede = carrega()
    rng = np.random.default_rng(2026)
    idx = rng.choice(len(X), AMOSTRA, replace=False)
    Xa, ca = X[idx], classe[idx]

    # 1. a preparação e a ordem das classes que o modelo espera
    print("1. Ponto flutuante, %d jatos sorteados de %d" % (AMOSTRA, len(X)))
    media, desvio = X.mean(0), X.std(0)
    preparos = {"entradas cruas": Xa, "média 0 e desvio 1": (Xa - media) / desvio}
    melhor = (0, None, None)
    for nome, Xp in preparos.items():
        escolha = passa_float(rede, Xp)[-1].argmax(1)
        ac, ordem = max(
            ((np.array(o)[escolha] == ca).mean(), o)
            for o in itertools.permutations("gqtwz"))
        print("   %-20s acurácia %.4f com as saídas na ordem %s" % (nome, ac, " ".join(ordem)))
        if ac > melhor[0]:
            melhor = (ac, nome, ordem)
    ac_float, preparo, ordem = melhor
    Xp = preparos[preparo]
    ordem = np.array(ordem)
    print("   usado daqui em diante: %s, ordem %s" % (preparo, " ".join(ordem)))

    # a mesma rede com a normalização dobrada na primeira camada:
    # W1 (x) + b1 = (W1 * desvio) ((x - média) / desvio) + (b1 + W1 média)
    dobrada = {"camadas": [dict(c) for c in rede["camadas"]]}
    c1 = dobrada["camadas"][0]
    c1["W"] = rede["camadas"][0]["W"] * desvio
    c1["b"] = rede["camadas"][0]["b"] + rede["camadas"][0]["W"] @ media
    Xn = (Xa - media) / desvio
    igual = (passa_float(dobrada, Xn)[-1].argmax(1) == passa_float(rede, Xp)[-1].argmax(1)).mean()
    print("   normalização dobrada na primeira camada: %.2f%% das escolhas iguais em float"
          % (100 * igual))

    for titulo, r, Xr in (("a rede como veio, entradas cruas", rede, Xp),
                          ("normalização dobrada na primeira camada", dobrada, Xn)):
        # 2. a faixa de cada camada
        print("\n2. Faixas e bits inteiros com sinal: %s" % titulo)
        saidas = passa_float(r, Xr)
        ix = bits_inteiros(np.abs(Xr).max())
        print("   %-16s máx %8.3f  99,9%% %8.3f  bits inteiros %d"
              % ("entrada", np.abs(Xr).max(), np.quantile(np.abs(Xr), 0.999), ix))
        inteiros = []
        for c, sd in zip(r["camadas"], saidas):
            I = bits_inteiros(np.abs(sd).max())
            inteiros.append(I)
            print("   %-16s máx %8.3f  99,9%% %8.3f  bits inteiros %d   (pesos: %d)"
                  % (c["nome"], np.abs(sd).max(), np.quantile(np.abs(sd), 0.999), I,
                     bits_inteiros(np.abs(c["W"]).max())))

        # 3. ponto fixo
        print("\n3. Ponto fixo, F bits de fração em entradas, pesos e saídas: %s" % titulo)
        print("   float: acurácia %.4f" % ac_float)
        escolha_float = saidas[-1].argmax(1)
        print("   %3s  %-24s  %9s  %14s" % ("F", "largura por camada", "acurácia", "igual ao float"))
        for F in FRACOES:
            y = passa_fixo(r, Xr, F, ix, inteiros)
            escolha = y.argmax(1)
            print("   %3d  %-24s  %9.4f  %13.2f%%"
                  % (F, " ".join(str(I + F) for I in [ix] + inteiros),
                     (ordem[escolha] == ca).mean(), 100 * (escolha == escolha_float).mean()))

    rede, Xp = dobrada, Xn

    # 4. numpy contra densa.py
    F = 8
    y = passa_fixo(rede, Xp[:CONFERE], F, ix, inteiros)
    diferentes = 0
    for n in range(CONFERE):
        a = [int(v) for v in satura(np.rint(Xp[n] * (1 << F)).astype(np.int64), ix + F)]
        for c, I in zip(rede["camadas"], inteiros):
            W = [[int(v) for v in linha] for linha in np.rint(c["W"] * (1 << F)).astype(np.int64)]
            b = [int(v) for v in np.rint(c["b"] * (1 << (2 * F))).astype(np.int64)]
            a = densa(a, W, b, F, c["ativacao"] == "relu", 48, I + F)
        diferentes += a != [int(v) for v in y[n]]
    print("\n4. numpy contra siena/reference.py, F = %d: %d de %d jatos com saída diferente"
          % (F, diferentes, CONFERE))


if __name__ == "__main__":
    main()
