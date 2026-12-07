"""Prepara as entradas da rede conv1D: os constituintes de cada jato.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with h5py --with numpy \\
        python experiments/prepara_constituintes.py

Lê os .h5 do conjunto "HLS4ML LHC Jet dataset (30 particles)" (Zenodo,
DOI 10.5281/zenodo.3601436, CC BY 4.0; aqui, arquivos da parte de validação)
em networks/jet_conv/dados/val/ e grava networks/jet_conv/dados/constituintes.npz:

  X       [jatos, PARTICULAS * 3]: de cada jato, as PARTICULAS de maior
          momento transverso, na ordem do arquivo (momento decrescente), e de
          cada uma o momento, eta e phi relativos ao jato. Cada grandeza com
          média 0 e desvio 1. Jato com menos partículas tem zeros (antes da
          normalização) no fim.
  classe  a classe de cada jato: g q w z t

Os .h5 podem ser apagados depois: só o .npz é lido pelo resto.
"""
import pathlib
import sys

import h5py
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
PASTA = REDES / "jet_conv/dados"
PARTICULAS = 16
GRANDEZAS = ["j1_ptrel", "j1_etarel", "j1_phirel"]
CLASSES = ["j_g", "j_q", "j_w", "j_z", "j_t"]


def main():
    Xs, cs = [], []
    for arq in sorted((PASTA / "val").glob("*.h5")):
        try:
            with h5py.File(arq) as f:
                nomes_p = [n.decode() for n in f["particleFeatureNames"][:]]
                nomes_j = [n.decode() for n in f["jetFeatureNames"][:]]
                # a lista de nomes das partículas tem um a mais que as colunas (o índice do jato)
                cols = [nomes_p.index(g) for g in GRANDEZAS]
                Xs.append(f["jetConstituentList"][:, :PARTICULAS, :][:, :, cols])
                cs.append(f["jets"][:, [nomes_j.index(c) for c in CLASSES]].argmax(1))
        except OSError as e:
            print("pulado %s: %s" % (arq.name, e))
    X = np.concatenate(Xs)
    classe = np.array(list("gqwzt"))[np.concatenate(cs)]
    media, desvio = X.mean((0, 1)), X.std((0, 1))
    X = ((X - media) / desvio).reshape(len(X), -1).astype(np.float32)
    np.savez_compressed(PASTA / "constituintes.npz", X=X, classe=classe)
    print("%d jatos, %d entradas cada; média %s, desvio %s" % (len(X), X.shape[1], media, desvio))
    print("por classe:", {c: int((classe == c).sum()) for c in "gqwzt"})


if __name__ == "__main__":
    main()
