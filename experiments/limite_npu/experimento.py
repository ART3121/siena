"""Os números finais do experimento, para a tile_cnn. Três partes independentes, cada uma de cerca de um minuto:

    .venv/bin/python experiments/limite_npu/experimento.py erros             # todas as quantizações, 20000 vetores
    .venv/bin/python experiments/limite_npu/experimento.py circuitos NOME... # gera, simula bit a bit e mede
    .venv/bin/python experiments/limite_npu/experimento.py lista             # os nomes

Grava em results/erros.json e results/circuitos.json (as partes se somam no arquivo).
"""
import concurrent.futures as cf
import json
import os
import pathlib
import sys
import time

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import dominio as d  # noqa: E402
import estresse  # noqa: E402
import gera  # noqa: E402
import mede  # noqa: E402
import planos as P  # noqa: E402
import quant  # noqa: E402

RES = AQUI / "results"
# planos de bit: larguras por camada, XB, G, FO, fração da caixa coberta sem saturar, calibrada
# inteiros (um DSP por faixa): WB, XB, S, fração da caixa, calibrada
QUANT = {
    "planos_8": ("planos", (14, 10, 5, 9, 12), 17, 2, 4, .5, True),
    "planos_10": ("planos", (15, 12, 6.7, 11, 12), 17, 2, 4, .5, True),
    "planos_15": ("planos", (18, 16, 11, 16, 16), 17, 3, 5, 1, True),
    "planos_15_perto": ("planos", (18, 16, 11, 16, 16), 17, 3, 5, 1, False),
    "mac_14": ("mac", 14, 17, 12, .5, True),
    "mac_14_perto": ("mac", 14, 17, 12, .5, False),
    "mac_18": ("mac", 18, 17, 16, 1, True),
    "mac_18_perto": ("mac", 18, 17, 16, 1, False),
}
# quantização, faixas, bits do endereço de um bloco de pesos
CIRC = {
    "p8_L1": ("planos_8", 1, 11), "p8_L8": ("planos_8", 8, 11),
    "p10_L1": ("planos_10", 1, 11), "p10_L1_estreita": ("planos_10", 1, 13), "p10_L2": ("planos_10", 2, 11), "p10_L4": ("planos_10", 4, 11),
    "p10_L8": ("planos_10", 8, 11), "p10_L16": ("planos_10", 16, 11),
    "p15_L1": ("planos_15", 1, 11), "p15_L8": ("planos_15", 8, 11),
    "m14_L1": ("mac_14", 1, 11), "m14_L2": ("mac_14", 2, 11), "m14_L4": ("mac_14", 4, 10), "m14_L8": ("mac_14", 8, 10),
    "m14_L16": ("mac_14", 16, 10), "m14_L32": ("mac_14", 32, 9),
    "m18_L1": ("mac_18", 1, 11), "m18_L4": ("mac_18", 4, 10),
    "m18_L1_perto": ("mac_18_perto", 1, 11), "m18_L4_perto": ("mac_18_perto", 4, 10),
}
_c = {}


def comum():
    if not _c:
        _c["rede"] = quant.preenchimento_constante(d.rede_float())
        _c["cal"], _c["caixa"] = d.calibra(3000), d.caixa(3000, 4242)
    return _c["rede"], _c["cal"], _c["caixa"]


def larguras(rede, WB, V, grupo):
    """largura por neurônio com a média pedida em cada camada; a parte fracionária vai para os mais sensíveis"""
    ordem, _ = P.reparte(rede, V, 81880 // grupo, grupo, grupo)
    fora = []
    for c, w, o in zip(rede["camadas"], WB, ordem):
        n = len(o)
        altos = int(round((w - np.floor(w)) * n / grupo)) * grupo      # a ordem já é da maior para a menor sensibilidade
        fora.append(np.r_[np.full(altos, int(np.ceil(w))), np.full(n - altos, int(np.floor(w)))].astype(int))
    return P.permuta(rede, ordem), fora


def quantiza(nome, L=1):
    """(a rede de referência, permutada ou não; as camadas em inteiros)"""
    rede, cal, caixa = comum()
    q = QUANT[nome]
    grupo = max(8, L)
    if q[0] == "planos":
        _, WB, XB, G, FO, beta, calibrada = q
        r, wb = larguras(rede, WB, P.sensibilidade(rede, cal[:1500]), grupo)
    else:
        _, WB, XB, S, beta, calibrada = q
        r = rede
    faixa = [np.maximum(a * 1.3, b * beta) for a, b in zip(P.maximos_reais(r, cal, 1.0), P.maximos_reais(r, caixa, 1.0))]
    if q[0] == "planos":
        qs = P.monta(r, faixa, wb, XB, G, 13 - G, FO=FO, grupo=grupo, tau=0.1)
    else:
        qs = P.monta_inteiro(r, faixa, WB, XB, S, 16)
    if calibrada:
        P.por_camadas(r, qs, cal, np.ones(len(cal)))
    return r, qs


def erro_de(nome):
    r, qs = quantiza(nome)
    return nome, P.erros(r, qs, d.teste())


def erro_hoje(j=None):
    """a NPU de hoje, tile_cnn com pesos de 20 bits (rede_fixa.json; o viés já traz o meio bit do arredondamento),
    ou outra rede no mesmo formato, `j`"""
    j = j or json.load(open(d.REDE / "rede_fixa.json"))
    rede = quant.preenchimento_constante(d.rede_float())
    XB = max(max(c["bits_entrada"], c["bits_saida"]) for c in j["camadas"])   # a NPU satura toda camada na mesma largura
    fora = {}
    for n, X in d.teste().items():
        a = np.clip(np.rint(X * 2.0 ** j["fracao_ativacoes"]), -2 ** 17, 2 ** 17 - 1)
        for c in j["camadas"]:
            W, b = np.array(c["pesos"], float), np.array(c["vies"], float)
            pre, pos = c.get("preenche", 0) or 0, c.get("posicoes", 1) or 1
            a = a[:, :(pos - 1) * (c.get("passo", 0) or 0) + c["entradas"] - 2 * pre]
            e = np.pad(a, ((0, 0), (pre, pre)))[:, np.arange(pos)[:, None] * (c.get("passo", 0) or 0) + np.arange(c["entradas"])]
            y = np.floor((e @ W.T + b) / 2.0 ** c["desloca"]).reshape(len(a), -1)
            a = np.clip(np.maximum(y, 0) if c["relu"] else y, -2.0 ** (XB - 1), 2.0 ** (XB - 1) - 1)
        y = quant.passa_float(rede, X)[-1][1]
        ok = (np.abs(y) < 2047).all(1)
        e = np.abs(a / 2.0 ** j["fracao_ativacoes"] - y)[ok]
        fora[n] = (float(e.mean()), float(e.max()))
    return "hoje", fora


def guarda(arq, novo):
    RES.mkdir(exist_ok=True)
    tudo = json.load(open(RES / arq)) if (RES / arq).exists() else {}
    tudo.update(novo)
    json.dump(tudo, open(RES / arq, "w"), indent=1, sort_keys=True)


def vetores(n):
    rng = np.random.default_rng(5)
    p = np.clip(np.rint(d.pulsos(40, 33) * 64), -2 ** 17, 2 ** 17 - 1)
    return np.vstack([p[:n], rng.integers(-2 ** 17, 2 ** 17, (n, 7)), rng.choice([-2 ** 17, 2 ** 17 - 1], (max(1, n // 4), 7))])


def circuitos(nomes, sementes=3):
    pastas, resumo = [], {}
    for n in nomes:
        qn, L, DA = CIRC[n]
        r, qs = quantiza(qn, L)
        o = mede.RAIZ / "build/limite" / n
        z = gera.gera(qs, o, "tile_cnn", L=L, DA=DA, vetores=vetores(max(1, min(20, L))))
        resumo[o.name] = {"quant": qn, "faixas": L, "palavras": z["T"], "cabem": z["cabe"], "bits_acc": z["AB"], "ciclos_previstos": z["ciclos"]}
        pastas.append(o)
    m = mede.mede(pastas, com_ecp5=sementes > 0, sementes=sementes)
    for k in m:
        resumo[pathlib.Path(k).name].update(m[k])
    with cf.ThreadPoolExecutor(4) as ex:
        for k, r in ex.map(estresse.roda, pastas):
            resumo[k]["estresse"] = "PASS" if "PASSED" in r else r
            print(k, r.splitlines()[0])
    guarda("circuitos.json", resumo)
    print(mede.tabela(m))


if __name__ == "__main__":
    t = time.time()
    if sys.argv[1:2] == ["erros"]:
        with cf.ProcessPoolExecutor(3) as ex:
            fs = [ex.submit(erro_hoje)] + [ex.submit(erro_de, n) for n in QUANT]
            novo = dict(f.result() for f in fs)
        guarda("erros.json", novo)
        for n, e in novo.items():
            print("%-16s %s" % (n, P.texto(e)))
    elif sys.argv[1:2] == ["circuitos"]:
        circuitos(sys.argv[2:] or list(CIRC))
    else:
        print("\n".join(CIRC))
    print("%.0f s" % (time.time() - t))
