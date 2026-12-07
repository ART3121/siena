"""Treina a rede conv1D da demonstração, só com numpy, sobre os constituintes dos jatos.

Uso, da raiz do projeto (depois de prepara_constituintes.py):

    uv run --no-project --python 3.12 --with numpy python experiments/treina_conv.py

A entrada é uma sequência de PARTICULAS posições com CANAIS canais. Cada
conv1D de CONVS é (filtros, núcleo, passo), sem preenchimento nas pontas
("valid") e com ReLU; depois vêm as densas de DENSAS, a última sem ReLU.
Entropia cruzada, Adam. Um quinto dos jatos fica fora do treino, para a
medida. Grava networks/jet_conv/rede.json.

No rede.json a conv1D é uma camada de janela: "entradas" é núcleo x canais,
"pesos" é [filtros][núcleo x canais] (a posição do núcleo por fora, o canal
por dentro), e "posicoes" e "passo" dizem quantas vezes a janela é aplicada
e de quantas ativações ela anda (passo da conv x canais).
"""
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
DADOS = "networks/jet_conv/dados/constituintes.npz"
SAIDA = REDES / "jet_conv/rede.json"

PARTICULAS, CANAIS = 16, 3
CONVS = [(8, 3, 1), (8, 3, 1)]
DENSAS = [32, 5]
ORDEM = "gqwzt"
EPOCAS, LOTE, PASSO = 40, 512, 1e-3


def main():
    d = np.load(RAIZ / DADOS)
    X, classe = d["X"].astype(np.float64), d["classe"]
    alvo = np.array([ORDEM.index(c) for c in classe])
    rng = np.random.default_rng(7)
    idx = rng.permutation(len(X))
    corte = len(X) // 5
    Xe, ye, Xt, yt = X[idx[:corte]], alvo[idx[:corte]], X[idx[corte:]], alvo[idx[corte:]]

    # cada camada: a janela (entradas), as saídas, as posições e o passo em ativações
    camadas, posicoes, canais = [], PARTICULAS, CANAIS
    for filtros, nucleo, passo in CONVS:
        p = (posicoes - nucleo) // passo + 1
        camadas.append({"tipo": "conv1d", "entradas": nucleo * canais, "saidas": filtros,
                        "posicoes": p, "passo": passo * canais, "ativacao": "relu"})
        posicoes, canais = p, filtros
    tamanho = posicoes * canais
    for l, s in enumerate(DENSAS):
        camadas.append({"tipo": "densa", "entradas": tamanho, "saidas": s, "posicoes": 1, "passo": 0,
                        "ativacao": "relu" if l < len(DENSAS) - 1 else "softmax"})
        tamanho = s
    for c in camadas:
        c["idx"] = np.arange(c["posicoes"])[:, None] * c["passo"] + np.arange(c["entradas"])
    Ws = [rng.normal(0, np.sqrt(2 / c["entradas"]), (c["saidas"], c["entradas"])) for c in camadas]
    bs = [np.zeros(c["saidas"]) for c in camadas]

    def passa(Xl):
        ativ, jan = [Xl], []
        for c, W, b in zip(camadas, Ws, bs):
            jan.append(ativ[-1][:, c["idx"]])                      # [lote, posições, entradas]
            z = (jan[-1] @ W.T + b).reshape(len(Xl), -1)
            ativ.append(np.maximum(z, 0) if c["ativacao"] == "relu" else z)
        return ativ, jan

    params = Ws + bs
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    t = 0
    for epoca in range(EPOCAS):
        ordem = rng.permutation(len(Xt))
        for ini in range(0, len(Xt), LOTE):
            lote = ordem[ini:ini + LOTE]
            ativ, jan = passa(Xt[lote])
            z = ativ[-1] - ativ[-1].max(1, keepdims=True)
            delta = np.exp(z)
            delta /= delta.sum(1, keepdims=True)
            delta[np.arange(len(lote)), yt[lote]] -= 1
            delta /= len(lote)
            gW, gb = [None] * len(Ws), [None] * len(Ws)
            for l in reversed(range(len(Ws))):
                c = camadas[l]
                dp = delta.reshape(len(lote), c["posicoes"], c["saidas"])
                gW[l] = np.einsum("nps,npe->se", dp, jan[l])
                gb[l] = dp.sum((0, 1))
                if l:
                    volta = dp @ Ws[l]                             # [lote, posições, entradas]
                    delta = np.zeros_like(ativ[l])
                    for p in range(c["posicoes"]):
                        delta[:, c["idx"][p]] += volta[:, p]
                    delta *= ativ[l] > 0
            t += 1
            for k, g in enumerate(gW + gb):
                m[k] = 0.9 * m[k] + 0.1 * g
                v[k] = 0.999 * v[k] + 0.001 * g * g
                params[k] -= PASSO * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8)
        ac = (passa(Xe)[0][-1].argmax(1) == ye).mean()
        print("época %d: acurácia %.4f em %d jatos fora do treino (%d no treino)"
              % (epoca + 1, ac, len(Xe), len(Xt)), flush=True)

    json.dump({
        "origem": "treina_conv.py, %d x %d, conv1D %s, densas %s" % (PARTICULAS, CANAIS, CONVS, DENSAS),
        "entradas": PARTICULAS * CANAIS,
        "entrada_normalizada": True,
        "dados": DADOS,
        "classes": list(ORDEM),
        "camadas": [{
            "nome": "%s%d" % ("conv" if c["tipo"] == "conv1d" else "densa", l + 1),
            **{k: c[k] for k in ("tipo", "entradas", "saidas", "posicoes", "passo", "ativacao")},
            "pesos": Ws[l].tolist(),
            "vies": bs[l].tolist(),
        } for l, c in enumerate(camadas)],
    }, open(SAIDA, "w"))
    print("gravado %s" % SAIDA)


if __name__ == "__main__":
    main()
