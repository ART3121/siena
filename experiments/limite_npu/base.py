"""Gera as NPUs de partida: o que o siena já sabe gerar, em build/limite/base_*."""
import concurrent.futures as cf
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from siena import npu_fixed  # noqa: E402

CONFIGS = [("tile_cnn", 1, False, 0), ("tile_cnn", 1, False, 1), ("tile_cnn", 4, False, 0), ("tile_cnn", 16, False, 0),
           ("jet_tagger", 1, False, 0), ("jet_conv", 1, False, 0), ("jet_mlp_b", 1, False, 0),
           ("jet_norm_lote", 1, False, 0), ("jet_podada", 1, True, 0), ("jet_linear", 1, False, 0),
           ("jet_larga", 1, False, 0)]


def gera(c):
    rede, macs, esparsa, rice = c
    nome = "base_%s_m%d%s%s" % (rede, macs, "_esparsa" if esparsa else "", "_rice" if rice else "")
    return npu_fixed.gera_serie(RAIZ / "networks" / rede, macs, 30, esparsa, saida=RAIZ / "build/limite" / nome, rice=rice)[0]


if __name__ == "__main__":
    with cf.ProcessPoolExecutor(4) as ex:
        for p in ex.map(gera, CONFIGS):
            print(p)
