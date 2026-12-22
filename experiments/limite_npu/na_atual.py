"""O que as otimizações que são só do gerador rendem na NPU ATUAL, cada uma isolada, sem tocar no Verilog.

    .venv/bin/python experiments/limite_npu/na_atual.py [NOME...]    # sem nomes, todos: menos de dois minutos
    .venv/bin/python experiments/limite_npu/na_atual.py erros        # meio minuto: o erro da escala por neurônio
                                                                     # com pesos de 16 a 20 bits e três deslocamentos

  larg    otimização 3: o acumulador com a largura provada para a tile_cnn, no lugar da regra XB + WB + kb + 1
  esc     otimização 5: uma escala por neurônio, pesos de 18 bits no lugar de 20, o mesmo deslocamento em todas
          as camadas, o maior em que os pesos cabem (15). Arredondamento comum. Só muda rede_fixa.json
  estr    otimização 11: a opção block_depth que o siena já tem, em 4096
  larg_esc    as duas primeiras juntas

A NPU de partida é a de base.py (results/base.json e a coluna de ALMs de results/calibra_alm.md).

O pacote siena não é alterado: a largura entra por cima de npu_compiler.dimensiona, só neste processo, e a rede
com escalas é gravada em build/. Cada NPU é simulada bit a bit com pulsos, entradas uniformes em toda a faixa e
os extremos dela. Grava em results/na_atual.json e results/na_atual_erros.json.
"""
import concurrent.futures as cf
import json
import math
import sys

import experimento as e                                               # fixa as variáveis de ambiente antes do numpy
import numpy as np

import dominio as d
import mede
import planos as P
from siena import npu_compiler, npu_fixed

ORIGEM = d.REDE / "rede_fixa.json"
REDES = mede.RAIZ / "build/limite/na_atual_redes"
# nome: (rede, MACs, largura provada, block_depth)
CASOS = {"larg_m1": ("atual", 1, True, 0), "esc_m1": ("escala", 1, False, 0),
         "estr_m1": ("atual", 1, False, 4096), "larg_esc_m1": ("escala", 1, True, 0),
         "larg_esc_m16": ("escala", 16, True, 0)}


def com_escala(j, WB=18, S=None):
    """rede_fixa.json com uma escala por neurônio: o mesmo formato, os mesmos campos. A última camada fica na
    escala da saída de hoje, para a porta não mudar. Sem S, o maior deslocamento em que os pesos cabem"""
    if S is None:
        for S in range(WB, 0, -1):
            try:
                return com_escala(j, WB, S)
            except AssertionError:
                pass
    comum, cal, caixa = e.comum()
    faixa = [np.maximum(a * 1.3, b) for a, b in zip(P.maximos_reais(comum, cal, 1.0), P.maximos_reais(comum, caixa, 1.0))]
    m, FA = 2 ** (WB - 1) - 1, j["fracao_ativacoes"]
    ant, novas = np.full(comum["entradas"], 2.0 ** FA), []
    for i, (c, f) in enumerate(zip(d.rede_float()["camadas"], j["camadas"])):
        ch = c.get("passo") or 0
        W = c["W"] / (np.tile(ant[:ch], c["entradas"] // ch) if ch else ant[:c["entradas"]])
        cj = np.minimum(m / np.abs(W).max(1) / 2.0 ** S, (2.0 ** 17 - 1) / np.maximum(faixa[i], 1e-9))
        if i == len(j["camadas"]) - 1:
            cj = np.full(c["saidas"], 2.0 ** FA)
        pesos, vies = np.rint(W * cj[:, None] * 2.0 ** S), np.rint(np.asarray(c["b"]) * cj * 2.0 ** S) + 2 ** (S - 1)
        assert np.abs(pesos).max() <= m, "os pesos da camada %d não cabem com este deslocamento" % i
        novas.append(dict(f, pesos=pesos.astype(int).tolist(), vies=vies.astype(np.int64).tolist(), desloca=S, bits_peso=WB,
                          bits_acc=64))
        ant = np.tile(cj, c.get("posicoes") or 1)
    return dict(j, camadas=novas, fracao_pesos=S)


def largura(j):
    """os bits que bastam para acc + viés, para qualquer entrada que caiba na porta (só o valor final conta, teorema 2)"""
    lo, hi, maior = np.full(7, -2.0 ** 17), np.full(7, 2.0 ** 17 - 1), 0.0
    for c in j["camadas"]:
        W, pre, pos, passo = np.array(c["pesos"], float), c.get("preenche") or 0, c.get("posicoes") or 1, c.get("passo") or 0
        n = (pos - 1) * passo + c["entradas"] - 2 * pre
        l_, h_ = np.pad(lo[:n], pre), np.pad(hi[:n], pre)
        yl, yh = [], []
        for p in range(pos):
            a, z = l_[p * passo:p * passo + c["entradas"]], h_[p * passo:p * passo + c["entradas"]]
            b = np.array(c["vies"][p] if c.get("vies_por_posicao") else c["vies"], float)
            yl.append(np.maximum(W, 0) @ a + np.minimum(W, 0) @ z + b)
            yh.append(np.maximum(W, 0) @ z + np.minimum(W, 0) @ a + b)
        yl, yh = np.concatenate(yl), np.concatenate(yh)
        maior = max(maior, -yl.min(), yh.max() + 1)
        lim = lambda y: np.clip(np.floor(y / 2.0 ** c["desloca"]), 0 if c["relu"] else -2.0 ** 17, 2.0 ** 17 - 1)  # noqa: E731
        lo, hi = lim(yl), lim(yh)
    return math.ceil(math.log2(maior)) + 1


def gera(nome):
    """a NPU do siena, com a largura trocada só aqui. O modelo de referência confere cada soma parcial contra a
    largura; aqui só o valor final precisa caber, e por isso ele recebe 64 bits"""
    rede, macs, provada, bloco = CASOS[nome]
    pasta = REDES / rede / "tile_cnn"
    j = json.load(open(pasta / "rede_fixa.json"))
    dimensiona, camada, bits = npu_compiler.dimensiona, npu_fixed.passa_camada, {}

    def troca(*a, **k):
        npu, prog = dimensiona(*a, **k)
        bits["regra"] = npu["AB"]
        if provada:
            npu["AB"] = largura(j)
        bits["usada"], bits["peso"] = npu["AB"], npu["WB"]
        return npu, prog
    npu_compiler.dimensiona, npu_fixed.passa_camada = troca, lambda a, c, ab, xb: camada(a, c, 64, xb)
    try:
        npu_fixed.gera_serie(pasta, macs, None, saida=mede.RAIZ / "build/limite" / ("na_atual_" + nome), bloco=bloco)
    finally:
        npu_compiler.dimensiona, npu_fixed.passa_camada = dimensiona, camada
    return nome, bits


def varre(k):
    """o erro com pesos de WB bits, `menos` abaixo do maior deslocamento em que eles cabem"""
    WB, menos = k
    j = json.load(open(ORIGEM))
    S = com_escala(j, WB)["camadas"][0]["desloca"] - menos
    return "%d_%d" % (WB, S), {"peso": WB, "desloca": S, "menos": menos, "erro": e.erro_hoje(com_escala(j, WB, S))[1]}


if __name__ == "__main__":
    if sys.argv[1:] == ["erros"]:
        with cf.ProcessPoolExecutor(3) as ex:
            res = dict(ex.map(varre, [(b, m) for b in (16, 17, 18, 19, 20) for m in (0, 1, 2)]))
        for k, v in res.items():
            print(k, {a: "%.3f / %.2f" % tuple(x) for a, x in v["erro"].items()})
        json.dump(res, open(e.RES / "na_atual_erros.json", "w"), indent=1, sort_keys=True)
        sys.exit()
    nomes = sys.argv[1:] or list(CASOS)
    j = json.load(open(ORIGEM))
    vet = e.vetores(12).astype(int).tolist()
    redes = {"atual": dict(j, jatos=vet), "escala": dict(com_escala(j), jatos=vet)}
    for n, r in redes.items():
        (REDES / n / "tile_cnn").mkdir(parents=True, exist_ok=True)
        json.dump(r, open(REDES / n / "tile_cnn" / "rede_fixa.json", "w"))
    with cf.ProcessPoolExecutor(3) as ex:
        res = dict(ex.map(gera, nomes))
        erros = dict(zip(redes, ex.map(e.erro_hoje, redes.values())))
    pastas = {n: mede.RAIZ / "build/limite" / ("na_atual_" + n) for n in nomes}
    um = [p for n, p in pastas.items() if CASOS[n][1] == 1]              # com 16 MACs, só área e simulação
    medidas = mede.mede(um, com_ecp5=True)
    medidas.update(mede.mede([p for p in pastas.values() if p not in um]))
    for n, p in pastas.items():
        res[n].update(medidas[p.resolve()], erro=erros[CASOS[n][0]][1], desloca=redes[CASOS[n][0]]["camadas"][0]["desloca"])
        print(n, {k: res[n].get(k) for k in ("teste", "usada", "peso", "alms_est", "dsp", "m10k", "latencia", "fmax_ecp5", "detalhe", "erros")})
        print("   ", {k: "%.3f / %.2f" % tuple(x) for k, x in res[n]["erro"].items()})
    e.guarda("na_atual.json", res)
