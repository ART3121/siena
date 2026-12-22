"""As entradas em que o erro é medido, e a rede em float (networks/tile_cnn).

pulsos    os 20000 pulsos sintéticos de tools/quantiza_janelas.py (mesma semente): os da tabela de erro
          que o projeto já usa
ruido     as 20 janelas de ruído de janelas.json
fase      pulsos fora de fase: a mesma forma deslocada de até +-1 amostra, amplitude de 0 a 1023
empilha   pulso no centro mais até dois pulsos fora do tempo (empilhamento), cada um de 0 a 1023 com
          distribuição exponencial, deslocados de -4 a +4 amostras
caixa     amostras sorteadas na faixa inteira da entrada de 12 bits: não parecem pulso; cobrem o domínio

A calibração (ajuste de escalas, arredondamento, redução) usa outra semente, e nunca estas entradas.
"""
import json
import pathlib
import sys

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))
from quantiza_janelas import AMPLITUDE, FORMA, carrega_rede, janelas  # noqa: E402

REDE = RAIZ / "networks" / "tile_cnn"
FORMA = np.array(FORMA)
RUIDO = np.array(json.load(open(REDE / "janelas.json", encoding="utf-8"))["janelas"], dtype=np.float64)
SIGMA = RUIDO.std()


def rede_float():
    return carrega_rede(REDE / "rede.json")


def forma_em(t):
    """a forma do pulso nas 7 amostras, deslocada de t amostras (interpolação linear, zero fora)"""
    n = np.arange(7)[None, :] - np.asarray(t)[:, None]
    return np.interp(n, np.arange(-1, 8), np.concatenate([[0], FORMA, [0]]), left=0, right=0)


def pulsos(n=20000, semente=2026):
    rng = np.random.default_rng(semente)
    return rng.uniform(0, AMPLITUDE, (n, 1)) * FORMA + rng.normal(0, SIGMA, (n, 7))


def fase(n, semente):
    rng = np.random.default_rng(semente)
    return rng.uniform(0, AMPLITUDE, (n, 1)) * forma_em(rng.uniform(-1, 1, n)) + rng.normal(0, SIGMA, (n, 7))


def empilha(n, semente):
    rng = np.random.default_rng(semente)
    x = rng.uniform(0, AMPLITUDE, (n, 1)) * forma_em(rng.uniform(-.2, .2, n)) + rng.normal(0, SIGMA, (n, 7))
    for _ in range(2):
        a = np.minimum(rng.exponential(120, (n, 1)), AMPLITUDE) * (rng.random((n, 1)) < .7)
        x += a * forma_em(rng.uniform(-4, 4, n))
    return np.minimum(x, 2047)


def caixa(n, semente):
    return np.random.default_rng(semente).uniform(-2048, 2047, (n, 7))


def teste():
    return {"pulsos": pulsos(), "ruido": RUIDO, "fase": fase(20000, 71), "empilha": empilha(20000, 72),
            "caixa": caixa(20000, 73)}


def calibra(n=20000):
    """outra semente: metade pulsos, um quarto fora de fase, um quarto empilhados, e ruído só"""
    rng = np.random.default_rng(9001)
    return np.vstack([pulsos(n // 2, 9002), fase(n // 4, 9003), empilha(n // 4, 9004), rng.normal(0, SIGMA, (n // 20, 7)),
                      rng.normal(0, 3 * SIGMA, (n // 20, 7))])


def camadas(rede, X):
    """por camada, a matriz de entradas do produto [vetor, posição, entradas] e a saída depois da ativação"""
    a, fora = X, []
    for c in rede["camadas"]:
        e = janelas(a, c)
        s = e @ c["W"].T + (c["b"] if c["b"].ndim == 2 else c["b"][None, :])
        a = s.reshape(len(a), -1)
        if c["ativacao"] == "relu":
            a = np.maximum(a, 0)
        fora.append((e, a))
    return fora


def saida(rede, X):
    return camadas(rede, X)[-1][1][:, 0]
