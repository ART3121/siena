"""Erro da tile_cnn contra o float, com pesos de P bits, em três escalas, e os M10K de cada P.

    python3 experiments/area_npu/estima_escalas.py [--pmin 10] [--pmax 20]

Escalas dos pesos (a fração das ativações fica em 6 bits, a de tools/quantiza_janelas.py):
  única        a mesma fração em todas as camadas: P menos os bits inteiros do maior peso da rede
  por camada   P menos os bits inteiros do maior peso da camada (a otimização 2)
  por neurônio P menos os bits inteiros do maior peso de cada neurônio de saída (filtro, na conv1D)

A conta é a de tools/quantiza_janelas.py (inteiros de 64 bits, com o meio bit de arredondamento no
viés), a mesma que confere bit a bit com a simulação; com escala por neurônio, cada saída desloca pela
sua fração. O erro é |fixo - float| na saída, em contagens do ADC, nos 20 mil pulsos sintéticos de
quantiza_janelas.py (semente 2026). Nada aqui passa por síntese.

M10K: os blocos de uma memória de 10944 palavras de P bits (os pesos da tile_cnn com 1 MAC) no
Cyclone V, na configuração de bloco que gasta menos (8K x 1, 4K x 2, 2K x 5, 1K x 10, 512 x 20,
256 x 40). É conta, não medida: o Quartus escolhe a configuração (veja block_depth em docs/guide.md).
"""
import argparse
import json
import pathlib
import sys

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "tools"))
import quantiza_janelas as q  # noqa: E402

FA = 6
MODOS = [(8192, 1), (4096, 2), (2048, 5), (1024, 10), (512, 20), (256, 40)]


def blocos(P, D):
    return min(-(-D // d) * -(-P // w) for d, w in MODOS)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pmin", type=int, default=10)
    ap.add_argument("--pmax", type=int, default=20)
    a = ap.parse_args()

    pasta = RAIZ / "networks/tile_cnn"
    rede = q.carrega_rede(pasta / "rede.json")
    ruido = np.array(json.load(open(pasta / "janelas.json", encoding="utf-8"))["janelas"], dtype=np.float64)
    n_ent = rede["entradas"]
    rng = np.random.default_rng(2026)
    pulsos = (rng.uniform(0, q.AMPLITUDE, (q.AMOSTRA, 1)) * np.array(q.FORMA)
              + rng.normal(0, ruido.std(), (q.AMOSTRA, n_ent)))
    saidas = q.passa_float(rede, np.vstack([ruido, pulsos]))
    ia = [q.ENTRADA_BITS] + [q.bits_inteiros(np.abs(s).max()) for s in saidas]
    ref = q.passa_float(rede, pulsos)[-1]
    xq = q.entrada_fixa(pulsos, FA)

    def erro(fw):
        """fw[l]: a fração da camada l, um inteiro ou um vetor com uma por neurônio de saída"""
        v = xq
        for l, c in enumerate(rede["camadas"]):
            f = np.asarray(fw[l])
            W = np.rint(c["W"] * 2.0 ** (f[:, None] if f.ndim else f)).astype(np.int64)
            b = np.rint(c["b"] * 2.0 ** (FA + f)).astype(np.int64) + (1 << (f - 1))
            acc = ((q.janelas(v, c) @ W.T + b) >> f).reshape(len(v), -1)
            if c["ativacao"] == "relu":
                acc = np.maximum(acc, 0)
            v = q.satura(acc, ia[l + 1] + FA)
        e = np.abs(v / 2.0 ** FA - ref)
        return e.mean(), e.max()

    iw = [q.bits_inteiros(np.abs(c["W"]).max()) for c in rede["camadas"]]
    iwn = [np.array([q.bits_inteiros(np.abs(w).max()) for w in c["W"]]) for c in rede["camadas"]]
    D = sum(c["W"].size for c in rede["camadas"])
    print("tile_cnn: %d pesos; bits inteiros do maior peso de cada camada: %s" % (D, iw))
    for l, c in enumerate(rede["camadas"]):
        v, n = np.unique(iwn[l], return_counts=True)
        print("  %-9s %5d pesos; neurônios por bits inteiros: %s"
              % (c["nome"], c["W"].size, ", ".join("%d: %d" % x for x in zip(v.tolist(), n.tolist()))))
    print()
    print("| P | M10K | única | por camada | por neurônio |")
    print("|---|---|---|---|---|")
    for P in range(a.pmin, a.pmax + 1):
        celula = lambda e: "%.3f / %.3f" % e  # noqa: E731
        u = celula(erro([P - max(iw)] * len(iw))) if P > max(iw) else "-"
        print("| %d | %d | %s | %s | %s |" % (P, blocos(P, D), u, celula(erro([P - i for i in iw])),
                                              celula(erro([P - i for i in iwn]))))
    print("\nerro: média / máximo de |fixo - float| na saída, em contagens do ADC, nos %d pulsos" % q.AMOSTRA)


if __name__ == "__main__":
    main()
