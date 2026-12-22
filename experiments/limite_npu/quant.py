"""Ponto fixo para as NPUs deste experimento: escala por neurônio, preenchimento constante, viés como peso.

A rede em float não muda de estrutura nem é treinada de novo. O que muda é como os seus pesos viram inteiros:

1. Preenchimento constante. A conv1d_1 tem viés por posição porque a normalização de lote foi dobrada
   nela: nas pontas, o preenchimento zero não leva o termo da normalização. Isso equivale a preencher
   com uma constante por canal (a média da normalização) e ter um viés só. O preenchimento passa a ser
   conteúdo inicial da memória de ativações, e o viés por posição some.
2. Escala por neurônio. ReLU é homogênea: relu(c z) = c relu(z), c > 0. Multiplicar a linha de pesos de um
   neurônio por c e dividir por c a coluna dele na camada seguinte não muda a função. Com um c real por
   neurônio, toda linha usa a palavra inteira de WB bits, e o deslocamento é o mesmo em toda a rede: não
   existe deslocador no hardware.

O viés como peso, os formatos inteiros das duas arquiteturas e o arredondamento estão em planos.py.
"""
import numpy as np

import dominio as d


def preenchimento_constante(rede):
    """a rede com o viés por posição trocado por um preenchimento constante por canal; confere a troca"""
    for i, c in enumerate(rede["camadas"]):
        c["pad"] = np.zeros(c.get("passo", 1) or 1)
        if not c.get("vies_por_posicao"):
            continue
        W, b, ch, pre = c["W"], c["b"], c["passo"], c["preenche"]
        meio = b[len(b) // 2]
        # nas pontas: b[p] - meio = soma, sobre as entradas da janela que caem no preenchimento, de W k * pad
        A, t = [], []
        for p in range(c["posicoes"]):
            idx = p * ch + np.arange(c["entradas"])
            fora = (idx < pre) | (idx >= pre + c["lidas"])
            M = np.zeros((W.shape[0], ch))
            for k in np.nonzero(fora)[0]:
                M[:, idx[k] % ch] += W[:, k]
            A.append(M)
            t.append(b[p] - meio)
        A, t = np.vstack(A), np.concatenate(t)
        pad, *_ = np.linalg.lstsq(A, t, rcond=None)
        c["residuo_pad"] = np.abs(A @ pad - t).max()
        c["pad"], c["b"] = pad, meio
        c["vies_por_posicao"] = False
    return rede


def janelas(a, c, pad):
    pre = c.get("preenche", 0)
    a = a[:, :c["lidas"]]
    if pre:
        lado = np.tile(pad, pre // len(pad))[None, :].repeat(len(a), 0)
        a = np.hstack([lado, a, lado])
    idx = np.arange(c.get("posicoes", 1))[:, None] * c.get("passo", 0) + np.arange(c["entradas"])
    return a[:, idx]


def passa_float(rede, X):
    a, fora = X, []
    for c in rede["camadas"]:
        e = janelas(a, c, c["pad"])
        a = (e @ c["W"].T + c["b"]).reshape(len(a), -1)
        if c["ativacao"] == "relu":
            a = np.maximum(a, 0)
        fora.append((e, a))
    return fora
