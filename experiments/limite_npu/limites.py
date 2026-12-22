"""As contas dos limites (results/limites.json): o que cada prova do documento usa de número.

    .venv/bin/python experiments/limite_npu/limites.py
"""
import itertools
import json
import math
import sys

import numpy as np

import experimento as e
import planos as P
import quant
import dominio as d


def entropia(v):
    _, n = np.unique(v, return_counts=True)
    p = n / n.sum()
    return float(-(p * np.log2(p)).sum())


def contagem(v):
    """log2 do número de tabelas diferentes com os mesmos valores, em outra ordem: n! / (n1! n2! ...)"""
    _, n = np.unique(v, return_counts=True)
    return (math.lgamma(n.sum() + 1) - sum(math.lgamma(x + 1) for x in n)) / math.log(2)


def ciclos():
    """leituras e produtos que cada organização tem de fazer, da estrutura da rede"""
    rede = e.comum()[0]
    r = {"produtos": 0, "difusao": 0, "ativacoes": 0, "produtos_sem_preenchimento": 0}
    for c in rede["camadas"]:
        pos, ni, no, pre = c.get("posicoes", 1) or 1, c["entradas"], c["saidas"], c.get("preenche", 0)
        r["produtos"] += pos * ni * no
        r["difusao"] += pos * ni                      # uma entrada por ciclo, lida por todas as faixas
        r["ativacoes"] += c["lidas"]                  # cada ativação lida uma vez
        fora = sum(sum(1 for k in range(ni) if not pre <= p * c.get("passo", 0) + k < pre + c["lidas"]) for p in range(pos)) if pre else 0
        r["produtos_sem_preenchimento"] += (pos * ni - fora) * no
    return r


def memoria():
    """tier 1: os inteiros de hoje, guardados sem perda; e o que as quantizações novas guardam"""
    j = json.load(open(d.REDE / "rede_fixa.json"))
    larg, h, k = 0, 0.0, 0.0
    for c in j["camadas"]:
        W = np.array(c["pesos"]).ravel()
        larg += W.size * 20
        h += W.size * entropia(W)
        k += contagem(W)
    r = {"contagem_exata_bits": k, "pesos": sum(np.size(c["pesos"]) for c in j["camadas"]), "bits_20": larg, "entropia_ordem0_bits": h}
    for n in ("planos_8", "planos_10", "planos_15", "mac_14"):
        qs = e.quantiza(n)[1]
        r[n] = P.digitos(qs) if n.startswith("planos") else int(sum(q["W"].size * q["WB"][0] for q in qs))
    return r


def sobra():
    """o que ainda há para tirar: entropia dos pesos novos (por camada e plano de largura igual) e o trabalho útil"""
    r = {}
    for n in ("planos_8", "planos_10", "planos_15", "mac_14"):
        qs = e.quantiza(n)[1]
        guard, h, rep = 0, 0.0, 0
        for q in qs:
            ni = q["c"]["entradas"]
            for wb in sorted(set(q["WB"].tolist())):
                W = q["W"][q["WB"] == wb][:, :ni]
                guard += W.size * wb
                h += W.size * entropia(W)
            rep += int((q["WB"] * ni).sum()) * q["c"]["posicoes"]
        r[n] = {"pesos_guardados": guard, "entropia_ordem0": h, "digitos_processados": rep}
    return r


def rice():
    """os pesos novos em código de Rice, com o melhor k por neurônio (4 bits de k por neurônio), em bits"""
    r = {}
    for n in ("planos_8", "planos_10", "planos_15", "mac_14", "mac_18"):
        fixo = cod = 0
        for q in e.quantiza(n)[1]:
            ni = q["c"]["entradas"]
            for w, wb in zip(q["W"], q["WB"]):
                w = np.asarray(w[:ni], dtype=np.int64)
                w = (w - 1) // 2 if q.get("d", 2) == 2 else w          # planos: o peso é ímpar, soma de dígitos +1 e -1
                z = np.where(w >= 0, 2 * w, -2 * w - 1)
                fixo += ni * int(wb)
                cod += 4 + min(int((z >> k).sum()) + ni * (1 + k) for k in range(18))
        r[n] = {"fixo": fixo, "rice": cod, "economia_blocos": (fixo - cod) / 10240}
    return r


def acumulador(nome="planos_10"):
    """a largura que a prova dá (intervalos) e a que uma entrada concreta exige (busca)"""
    import gera
    qs = e.quantiza(nome)[1]
    provado = gera.limites(qs, 12)[0]
    rng = np.random.default_rng(1)
    lo, hi = -2 ** 17, 2 ** 17 - 1

    def fins(vet):
        a, fora = np.floor(vet / 2.0 ** (P.PORTA - qs[0]["FA"])), []
        for q in qs:
            x, ni, G = quant.janelas(a, q["c"], q["pad"]), q["c"]["entradas"], 2.0 ** q["G"]
            cx, cb = gera.codigo(q["W"][:, :ni], q["WB"]), gera.codigo(q["W"][:, ni], q["WB"] + q["E"])
            ac, m = np.zeros(x.shape[:2] + (len(cb),)), np.zeros(len(vet))
            for p in range(int((q["WB"] + q["E"]).max())):
                vivo, com_x = p < q["WB"] + q["E"], p < q["WB"]
                n = np.floor(ac / 2) + (x @ ((2.0 * ((cx >> p) & 1) - 1) * com_x[:, None]).T) * G + (2.0 * ((cb >> p) & 1) - 1) * 2.0 ** q["M"] * G
                ac = np.where(vivo, n, ac)
                m = np.maximum(m, np.maximum(-ac, ac + 1).max((1, 2)))
            fora.append(m)
            a = P.limita(ac, q).reshape(len(vet), -1)
        return np.array(fora)
    pop = np.vstack([np.array(list(itertools.product([lo, hi], repeat=7)), float), rng.integers(lo, hi, (3000, 7)).astype(float)])
    m = fins(pop)
    melhor = 0.0
    for l in range(len(qs)):
        ids = np.argsort(-m[l])[:40]
        x, b = pop[ids], m[l][ids]
        for _ in range(60):
            y = x.copy()
            k = rng.integers(0, 7, len(x))
            i = np.arange(len(x))
            y[i, k] = np.clip(np.rint(y[i, k] + rng.normal(0, 1, len(x)) * 2.0 ** rng.uniform(6, 18, len(x))), lo, hi)
            v = fins(y)[l]
            ok = v > b
            x[ok] = y[ok]
            b = np.maximum(b, v)
        melhor = max(melhor, float(b.max()))
    return {"provado": provado, "exigido_por_uma_entrada": math.ceil(math.log2(melhor)) + 1, "maior_valor_log2": math.log2(melhor)}


def distorcao():
    """erro contra bits: a inclinação medida, comparada com os 6 dB por bit da teoria"""
    rede, cal, caixa = e.comum()
    T = {"pulsos": d.pulsos(3000, 77), "fase": d.fase(3000, 78)}
    fora = []
    faixa = [np.maximum(a * 1.3, b * .5) for a, b in zip(P.maximos_reais(rede, cal, 1.0), P.maximos_reais(rede, caixa, 1.0))]
    for menos in (0, 1, 2, 3, 4, 5):
        WB = [np.full(c["saidas"], w - menos) for c, w in zip(rede["camadas"], (18, 14, 9, 13, 15))]
        linha = {"digitos": 0}
        for modo in ("perto", "calibrada"):
            qs = P.monta(rede, faixa, WB, 17, 3, 10, FO=5, grupo=1, tau=.1)
            if modo == "calibrada":
                P.por_camadas(rede, qs, cal, np.ones(len(cal)))
            linha["digitos"] = P.digitos(qs)
            linha[modo] = {}
            for n, X in T.items():
                y = quant.passa_float(rede, X)[-1][1]
                linha[modo][n] = float(np.sqrt(((P.passa(qs, X) - y) ** 2).mean()))
        fora.append(linha)
    return fora


if __name__ == "__main__":
    partes = {"ciclos": ciclos, "memoria": memoria, "sobra": sobra, "rice": rice, "acumulador": acumulador, "distorcao": distorcao}
    for n in sys.argv[1:] or partes:
        r = partes[n]()
        e.guarda("limites.json", {n: r})
        print(n, json.dumps(r))
