"""Grava amostras de entrada para a CNN de referência (networks/tile_cnn): janelas de 7 amostras do ADC.

Uso:  python tools/pulsos_tile.py SAIDA.npy [N]

São as janelas de ruído de networks/tile_cnn/janelas.json e N pulsos sintéticos (20000 se N faltar),
feitos como tools/quantiza_janelas.py os faz: amplitude sorteada de 0 a 1023 contagens vezes a forma
do pulso, mais ruído gaussiano com o desvio das janelas de ruído. A forma é aproximada (está em
quantiza_janelas.py) e não é dado do TileCal: serve para `siena prepare` medir as faixas e escolher
os bits, e para o exemplo do guia (docs/guide.md, seção 2).
"""
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from quantiza_janelas import AMPLITUDE, FORMA  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    n = int(sys.argv[2]) if len(sys.argv) == 3 else 20000
    ruido = np.array(json.loads((RAIZ / "networks/tile_cnn/janelas.json").read_text(encoding="utf-8"))["janelas"],
                     dtype=np.float64)
    rng = np.random.default_rng(2026)
    pulsos = rng.uniform(0, AMPLITUDE, (n, 1)) * np.array(FORMA) + rng.normal(0, ruido.std(), (n, len(FORMA)))
    np.save(sys.argv[1], np.vstack([ruido, pulsos]))
    print("%s: %d janelas de ruído e %d pulsos de 0 a %d contagens, 7 amostras cada"
          % (sys.argv[1], len(ruido), n, AMPLITUDE))


if __name__ == "__main__":
    main()
