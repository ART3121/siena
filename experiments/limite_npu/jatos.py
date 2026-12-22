"""As duas arquiteturas nas redes de jatos que se deixam avaliar aqui: o mesmo circuito, outros parâmetros.

    .venv/bin/python experiments/limite_npu/jatos.py          # cerca de um minuto

As entradas são os 100 jatos de rede_fixa.json, com variação de amplitude e o arredondamento da entrada
desfeito ao acaso: metade calibra, metade testa. "hoje" é a aritmética da NPU atual, que nestas redes só
trunca; a conta foi conferida contra as saídas esperadas do banco de testes que o Verilog atual passa.
Grava em results/jatos.json.
"""
import concurrent.futures as cf
import json

import experimento as e                                               # fixa as variáveis de ambiente antes do numpy
import numpy as np

import dominio as d
import estresse
import gera
import mede
import planos as P
import quant

P.PORTA = 8                                                           # porta de 13 bits, 5 inteiros
EB = 5
# rede, arquitetura, bits do peso, XB, S (inteiros), faixas, bits do endereço de um bloco
CASOS = [("jet_conv", "planos", 12, 14, None, 4, 10), ("jet_mlp_b", "planos", 10, 13, None, 4, 9),
         ("jet_norm_lote", "planos", 10, 13, None, 4, 10), ("jet_linear", "planos", 12, 14, None, 1, 8),
         ("jet_conv", "mac", 14, 14, 10, 4, 9), ("jet_mlp_b", "mac", 12, 14, 8, 4, 8),
         ("jet_norm_lote", "mac", 12, 14, 8, 4, 9), ("jet_linear", "mac", 14, 14, 10, 1, 8)]


def carrega(n):
    r = d.carrega_rede(d.RAIZ / "networks" / n / "rede.json")
    for c in r["camadas"]:
        c["ativacao"] = "relu" if c["ativacao"] == "relu" else "linear"      # compara-se a soma antes da softmax
        c["preenche"], c["passo"], c["posicoes"] = c.get("preenche") or 0, c.get("passo") or 0, c.get("posicoes") or 1
    return quant.preenchimento_constante(r), json.load(open(d.RAIZ / "networks" / n / "rede_fixa.json"))


def hoje(j, X):
    FA = j["fracao_ativacoes"]
    XB = max(max(c["bits_entrada"], c["bits_saida"]) for c in j["camadas"])
    a = np.clip(np.rint(X * 2 ** FA), -2 ** (XB - 1), 2 ** (XB - 1) - 1)
    for c in j["camadas"]:
        W, b = np.array(c["pesos"], float), np.array(c["vies"], float)
        k = np.arange(c.get("posicoes") or 1)[:, None] * (c.get("passo") or 0) + np.arange(c["entradas"])
        y = np.floor((a[:, k] @ W.T + b) / 2 ** c["desloca"]).reshape(len(a), -1)
        a = np.clip(np.maximum(y, 0) if c["relu"] else y, -2 ** (XB - 1), 2 ** (XB - 1) - 1)
    return a / 2 ** FA


def dados(j):
    X, q = np.array(j["jatos"]) / 2.0 ** j["fracao_ativacoes"], 2.0 ** -(j["fracao_ativacoes"] + 1)
    rng = np.random.default_rng(3)

    def varia(A, k):
        return (np.repeat(A, k, 0) * rng.normal(1, .1, (len(A) * k, 1)) + rng.uniform(-q, q, (len(A) * k, A.shape[1]))).clip(-15.9, 15.9)
    return varia(X[::2], 60), varia(X[1::2], 40)


def um(c):
    n, tipo, WB, XB, S, L, DA = c
    r, j = carrega(n)
    cal, teste = dados(j)
    faixa = [a * 2.0 for a in P.maximos_reais(r, cal, 1.0)]
    if tipo == "planos":
        qs = P.monta(r, faixa, [WB] * len(r["camadas"]), XB, 2, XB - 3, FA=8, FO=6, eb=EB, grupo=L, tau=.1)
    else:
        qs = P.monta_inteiro(r, faixa, WB, XB, S, XB - 1, FA=8, FO=6, eb=EB)
    P.por_camadas(r, qs, cal, np.ones(len(cal)), lam=1e-2)
    y = quant.passa_float(r, teste)[-1][1]
    novo, atual = np.abs(P.passa(qs, teste) - y), np.abs(hoje(j, teste) - y)
    o = mede.RAIZ / ("build/limite/%s_%s_L%d" % (n, tipo, L))
    z = gera.gera(qs, o, n, L=L, DA=DA, vetores=np.clip(np.rint(teste[:12] * 2.0 ** P.PORTA), -4096, 4095), eb=EB)
    return o.name, {"rede": n, "tipo": tipo, "faixas": L, "camadas": len(r["camadas"]), "bits_acc": z["AB"],
                    "erro": [float(novo.mean()), float(novo.max())], "hoje": [float(atual.mean()), float(atual.max())]}


if __name__ == "__main__":
    with cf.ProcessPoolExecutor(3) as ex:
        res = dict(ex.map(um, CASOS))
    m = mede.mede([mede.RAIZ / "build/limite" / k for k in res])
    for p, v in m.items():
        res[p.name].update(v)
        if res[p.name]["camadas"] == 1:
            res[p.name]["m10k"] += 1    # rede de uma camada só escreve pela porta A, que a contagem de área deixa de fora (planes_ram2.v)
    for k in res:
        r = estresse.roda(mede.RAIZ / "build/limite" / k)[1]
        res[k]["estresse"] = "PASS" if "PASSED" in r else r
        print(k, r.splitlines()[0])
    base = {}
    for n in {c[0] for c in CASOS}:
        base["base_" + n] = dict(mede.cyclonev(mede.RAIZ / ("build/limite/base_%s_m1" % n)), rede=n, tipo="hoje", faixas=1)
        base["base_" + n].update({k: v for k, v in mede.simula(mede.RAIZ / ("build/limite/base_%s_m1" % n)).items()})
    e.guarda("jatos.json", {**res, **base})
    print(mede.tabela(m))
