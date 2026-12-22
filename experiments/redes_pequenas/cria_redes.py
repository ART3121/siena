"""Redes substitutas do tamanho das redes de reconstrução online, com pesos aleatórios, para medir o hardware.

Uso, da raiz do projeto:

    python3 experiments/redes_pequenas/cria_redes.py [--palavra P]

Não há rede pequena do TileCal treinada à mão: estas têm a forma das que o
campo usa (centenas de parâmetros, janela de 9 amostras) e pesos sorteados,
com semente fixa. Servem para medir área, latência e o teste bit a bit, que
dependem da forma da rede e dos bits, quase nada dos valores dos pesos. A
saída delas não é uma energia: nenhum erro de física sai daqui.

  tile_mlp        MLP de 5 camadas, 9 -> 10 -> 6 -> 4 -> 3 -> 1 (189 pesos,
                  213 parâmetros), no lugar da rede "200 pesos, 5 camadas".
                  A primeira camada é uma conv1D de uma posição, com o núcleo
                  do tamanho da janela: é a densa da MLP, e no modo stream
                  ela lê as últimas 9 amostras
  tile_cnn_same   a forma da CNN do GSoC 2026 (conv 1 -> 4 de núcleo 5,
                  conv 4 -> 3 de núcleo 3, densa 27 -> 1; 91 parâmetros),
                  com preenchimento "same", que é suposição
  tile_cnn_valid  a mesma sem preenchimento (73 parâmetros): o que a rede
                  ganha se for treinada assim

A quantização é a de tools/quantiza_janelas.py com --palavra (a receita da
tile_cnn): entrada de 12 bits inteiros, FA bits de fração nas ativações,
pesos de P bits com a fração de cada camada pelo maior peso dela, bits
inteiros de cada camada pela faixa medida em ruído e pulsos sintéticos. O
pulso de 9 pontos é o de quantiza_janelas.py com um zero de cada lado
(aproximado, não é dado do TileCal), e o ruído é gaussiano com o desvio das
janelas de networks/tile_cnn/janelas.json.

Grava, em experiments/redes_pequenas/redes/NOME/: rede.json (float),
rede_fixa.json (o formato de quantiza_janelas.py) e as configurações do
siena (npu_m1.toml, stream_200.toml, stream_400.toml).
"""
import argparse
import json
import pathlib
import sys

import numpy as np

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(RAIZ))                      # the siena package
sys.path.insert(0, str(RAIZ / "tools"))
import quantiza_janelas as q  # noqa: E402
from siena.reference import ativacoes_lidas, camada as passa_camada  # noqa: E402

JANELA = 9
FORMA = [0.0] + q.FORMA + [0.0]                    # o pico no centro da janela de 9
FA = 6
SEMENTE = 2026

# por camada: tipo, entradas (a janela da conv), saídas, posições, passo, preenchimento, ativação
REDES = {
    "tile_mlp": [("conv1d", 9, 10, 1, 1, 0, "relu"), ("densa", 10, 6, 1, 0, 0, "relu"),
                 ("densa", 6, 4, 1, 0, 0, "relu"), ("densa", 4, 3, 1, 0, 0, "relu"),
                 ("densa", 3, 1, 1, 0, 0, "linear")],
    "tile_cnn_same": [("conv1d", 5, 4, 9, 1, 2, "relu"), ("conv1d", 12, 3, 9, 4, 4, "relu"),
                      ("densa", 27, 1, 1, 0, 0, "linear")],
    "tile_cnn_valid": [("conv1d", 5, 4, 5, 1, 0, "relu"), ("conv1d", 12, 3, 3, 4, 0, "relu"),
                       ("densa", 9, 1, 1, 0, 0, "linear")],
}

CONFIGS = {
    "npu_m1.toml": ('[target]\narchitecture = "npu"\nmacs = 1\n\n[measure]\nfpga = "cyclone_v"\n'),
    "stream_200.toml": ('[target]\narchitecture = "dataflow"\ninput = "stream"\nclock_mhz = 200\nrate_mhz = 40\n'
                        'multiply = "dsp"\n\n[measure]\nfpga = "kintex_ultrascale"\n'),
    "stream_400.toml": ('[target]\narchitecture = "dataflow"\ninput = "stream"\nclock_mhz = 400\nrate_mhz = 40\n'
                        'multiply = "dsp"\n\n[measure]\nfpga = "kintex_ultrascale"\n'),
}


def sorteia(nome, forma, rng):
    """a rede em float, no formato de rede.json, com pesos de He e vieses de poucas contagens"""
    camadas = []
    for i, (tipo, ne, ns, pos, passo, pre, atv) in enumerate(forma):
        desvio = np.sqrt((2.0 if atv == "relu" else 1.0) / ne)
        c = {"nome": "%s_%d" % (tipo, i), "tipo": tipo, "entradas": ne, "saidas": ns, "ativacao": atv,
             "pesos": rng.normal(0, desvio, (ns, ne)).tolist(), "vies": rng.normal(0, 4.0, ns).tolist()}
        if tipo == "conv1d":
            c.update(posicoes=pos, passo=passo)
            if pre:
                c["preenche"] = pre
        camadas.append(c)
    return {"origem": "experiments/redes_pequenas/cria_redes.py, pesos aleatórios (semente %d)" % SEMENTE,
            "entradas": JANELA, "camadas": camadas}


def carrega(rede):
    for c in rede["camadas"]:
        c["W"] = np.array(c["pesos"], dtype=np.float64)
        c["b"] = np.array(c["vies"], dtype=np.float64)
        c["lidas"] = ativacoes_lidas(c)
    return rede


def quantiza(nome, rede, palavra, rng):
    sigma = np.array(json.load(open(RAIZ / "networks/tile_cnn/janelas.json", encoding="utf-8"))["janelas"]).std()
    ruido = rng.normal(0, sigma, (q.TESTE[0] * 10, JANELA))
    pulsos = rng.uniform(0, q.AMPLITUDE, (q.AMOSTRA, 1)) * np.array(FORMA) + rng.normal(0, sigma, (q.AMOSTRA, JANELA))
    lim = 2.0 ** (q.ENTRADA_BITS - 1)
    fora = np.vstack([np.full((1, JANELA), lim - 1), np.full((1, JANELA), -lim),
                      rng.uniform(-lim, lim, (q.TESTE[2] - 2, JANELA))])

    saidas = q.passa_float(rede, np.vstack([ruido, pulsos]))
    ia = [q.ENTRADA_BITS] + [q.bits_inteiros(np.abs(s).max()) for s in saidas]
    iw = [q.bits_inteiros(np.abs(c["W"]).max()) for c in rede["camadas"]]
    FW = [palavra - i for i in iw]

    # os vetores de teste intercalados como em quantiza_janelas.py: um fora, um ruído, três pulsos
    teste = np.vstack([ruido[:q.TESTE[0]], pulsos[:q.TESTE[1]], fora])
    grupos = ["ruido"] * q.TESTE[0] + ["pulsos"] * q.TESTE[1] + ["fora"] * len(fora)
    filas = {g: [i for i, gi in enumerate(grupos) if gi == g] for g in ("fora", "ruido", "pulsos")}
    ordem = []
    while any(filas.values()):
        for g, quantos in (("fora", 1), ("ruido", 1), ("pulsos", 3)):
            ordem += filas[g][:quantos]
            filas[g] = filas[g][quantos:]
    teste, grupos = teste[ordem], [grupos[i] for i in ordem]
    Wq, bq = q.quantiza(rede, FW, FA)
    xq = q.entrada_fixa(teste, FA)
    yq = q.passa_fixo(rede, xq, Wq, bq, FW, FA, ia)

    camadas = []
    for l, c in enumerate(rede["camadas"]):
        bits_e, bits_w = ia[l] + FA, iw[l] + FW[l]
        f = {"nome": c["nome"], "entradas": c["entradas"], "saidas": c["saidas"],
             "bits_entrada": bits_e, "bits_peso": bits_w, "bits_saida": ia[l + 1] + FA,
             "bits_acc": bits_e + bits_w + int(np.ceil(np.log2(c["entradas"]))) + 1,
             "desloca": FW[l], "relu": c["ativacao"] == "relu",
             "pesos": Wq[l].tolist(), "vies": bq[l].tolist()}
        if c["tipo"] == "conv1d":                   # com uma posição também: é o que abre a janela no stream
            f.update(posicoes=c["posicoes"], passo=c["passo"])
            if c.get("preenche"):
                f["preenche"] = c["preenche"]
        camadas.append(f)

    for x, y in zip(xq.tolist(), yq.tolist()):     # numpy contra o modelo de referência do siena
        a = x
        for c in camadas:
            a = passa_camada(a, c)
        assert a == y, "%s: numpy e reference.py discordam" % nome
    yf = q.passa_float(rede, teste)[-1].ravel()
    if np.ptp(yq) == 0:
        raise SystemExit("%s: a saída é constante nos vetores de teste, troque a semente" % nome)

    def erro(X):
        y = q.passa_fixo(rede, q.entrada_fixa(X, FA), Wq, bq, FW, FA, ia) / 2.0 ** FA
        return np.abs(y.ravel() - q.passa_float(rede, X)[-1].ravel())
    e = erro(pulsos)
    return {"origem": rede["origem"] + "; pesos de %d bits, %d de fração nas ativações" % (palavra, FA),
            "fracao_pesos": FW, "fracao_ativacoes": FA, "camadas": camadas, "jatos": xq.tolist(),
            "grupos": grupos, "saida_float": yf.tolist()}, e


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--palavra", type=int, default=16, help="bits dos pesos (padrão 16, o da tile_cnn)")
    a = ap.parse_args()
    for nome, forma in REDES.items():
        rng = np.random.default_rng(SEMENTE)
        rede = sorteia(nome, forma, rng)
        pasta = AQUI / "redes" / nome
        pasta.mkdir(parents=True, exist_ok=True)
        json.dump({k: v for k, v in rede.items()}, open(pasta / "rede.json", "w", encoding="utf-8"))
        fixa, e = quantiza(nome, carrega(rede), a.palavra, rng)
        json.dump(fixa, open(pasta / "rede_fixa.json", "w", encoding="utf-8"))
        for arq, texto in CONFIGS.items():
            (pasta / arq).write_text("# Escrito por experiments/redes_pequenas/cria_redes.py.\n" + texto,
                                     encoding="utf-8")
        cs = fixa["camadas"]
        pesos = sum(c["entradas"] * c["saidas"] for c in cs)
        params = pesos + sum(c["saidas"] for c in cs)
        macs = sum(c.get("posicoes", 1) * c["saidas"] * c["entradas"] for c in cs)
        print("%-15s %d camadas, %d pesos, %d parâmetros, %d multiplicações por janela; "
              "|fixo - float| nos pulsos: média %.3f, máx %.3f contagens"
              % (nome, len(cs), pesos, params, macs, e.mean(), e.max()))
        print("  %-10s %8s %6s %6s %6s %8s" % ("camada", "entrada", "peso", "saída", "acc", "desloca"))
        for c in cs:
            print("  %-10s %8d %6d %6d %6d %8d" % (c["nome"], c["bits_entrada"], c["bits_peso"],
                                                  c["bits_saida"], c["bits_acc"], c["desloca"]))


if __name__ == "__main__":
    main()
