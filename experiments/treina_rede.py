"""Treina uma rede de jet tagging, só com numpy, para a demonstração da NPU.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with pyarrow --with numpy \\
        python experiments/treina_rede.py [NOME TAMANHO ...]

Sem argumentos, jet_mlp_b com 16 32 16 5. Os tamanhos são os das camadas, da
entrada (16) à saída (5); só dois (16 5) dão uma rede linear, sem ReLU.
Entradas com média 0 e desvio 1, ReLU nas camadas do meio, entropia cruzada,
Adam. Treina em TREINO jatos e mede em TESTE jatos que não entraram no
treino. Grava networks/NOME/rede.json, no formato de exporta_keras.py, com as
saídas na ordem g q w z t.
"""
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
from analisa_dados import carrega  # noqa: E402

ORDEM = "gqwzt"
TREINO, TESTE = 300_000, 100_000
EPOCAS, LOTE, PASSO = 8, 512, 2e-3


def passa(Ws, bs, X):
    ativ = [X]
    for l, (W, b) in enumerate(zip(Ws, bs)):
        z = ativ[-1] @ W.T + b
        ativ.append(np.maximum(z, 0) if l < len(Ws) - 1 else z)
    return ativ


def main():
    nome = sys.argv[1] if len(sys.argv) > 2 else "jet_mlp_b"
    FORMA = [int(v) for v in sys.argv[2:]] if len(sys.argv) > 2 else [16, 32, 16, 5]
    SAIDA = REDES / nome / "rede.json"
    X, classe, _ = carrega()
    media, desvio = X.mean(0), X.std(0)
    alvo = np.array([ORDEM.index(c) for c in classe])
    rng = np.random.default_rng(7)
    idx = rng.permutation(len(X))
    it, ie = idx[:TREINO], idx[TREINO:TREINO + TESTE]
    Xt, yt = (X[it] - media) / desvio, alvo[it]
    Xe, ye = (X[ie] - media) / desvio, alvo[ie]

    Ws = [rng.normal(0, np.sqrt(2 / e), (s, e)) for e, s in zip(FORMA, FORMA[1:])]
    bs = [np.zeros(s) for s in FORMA[1:]]
    params = Ws + bs
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    t = 0
    for epoca in range(EPOCAS):
        ordem = rng.permutation(TREINO)
        for ini in range(0, TREINO, LOTE):
            lote = ordem[ini:ini + LOTE]
            ativ = passa(Ws, bs, Xt[lote])
            z = ativ[-1] - ativ[-1].max(1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(1, keepdims=True)
            delta = p
            delta[np.arange(len(lote)), yt[lote]] -= 1
            delta /= len(lote)
            gW, gb = [], []
            for l in reversed(range(len(Ws))):
                gW.insert(0, delta.T @ ativ[l])
                gb.insert(0, delta.sum(0))
                if l:
                    delta = (delta @ Ws[l]) * (ativ[l] > 0)
            t += 1
            for k, g in enumerate(gW + gb):
                m[k] = 0.9 * m[k] + 0.1 * g
                v[k] = 0.999 * v[k] + 0.001 * g * g
                params[k] -= PASSO * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8)
        ac = (passa(Ws, bs, Xe)[-1].argmax(1) == ye).mean()
        print("época %d: acurácia %.4f em %d jatos fora do treino" % (epoca + 1, ac, TESTE))

    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    json.dump({
        "origem": "treina_rede.py, %s" % " -> ".join(map(str, FORMA)),
        "entradas": FORMA[0],
        "entrada_normalizada": True,
        "camadas": [{
            "nome": "densa%d" % (l + 1),
            "tipo": "densa",
            "entradas": FORMA[l],
            "saidas": FORMA[l + 1],
            "ativacao": "relu" if l < len(Ws) - 1 else "softmax",
            "pesos": Ws[l].tolist(),
            "vies": bs[l].tolist(),
        } for l in range(len(Ws))],
    }, open(SAIDA, "w"))
    print("gravado %s" % SAIDA)


if __name__ == "__main__":
    main()
