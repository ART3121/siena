"""O ponto fixo da NPU de planos de bit, e o seu arredondamento.

Pesos em dígitos +-1. Um peso de WB bits (b0 o menos significativo) vale W = soma de (2 b_i - 1) 2**i: os
ímpares de -(2**WB - 1) a 2**WB - 1. Todo plano é a mesma operação, somar ou subtrair x, e não existe plano
de sinal com tratamento próprio.

A conta de uma linha: y = piso((soma de W[k] x[k] + B 2**M) / 2**S), com S = WB + E - 1 - G: G bits do
acumulador ficam abaixo de x, e E planos no fim só têm o viés, que por isso tem WB + E dígitos. Nas camadas
com ReLU, y < 0 vira 0 e y >= 2**XB vira o valor com os 3 bits de cima em 1 (planes_out.v). A última camada
sai inteira, sem limite (a saída não vai para a memória).

WB, S e E são de cada neurônio: o circuito lê o fim do plano no fluxo de pesos, e a largura não lhe custa nada.
Escala por neurônio (ReLU é homogênea) e preenchimento constante: ver quant.py.

O arredondamento (`por_camadas`) vai da primeira camada à última, com as entradas que o hardware vai ver.
Não treina nada: os alvos são as somas da rede de referência, e o que se escolhe é para que lado cada peso
arredonda, de modo que os erros da mesma soma se cancelem em vez de se acumularem.
"""
import numpy as np

import quant


def impar(v, m):
    """o ímpar representável mais próximo de v, em [-m, m]"""
    return np.clip(2 * np.floor(v / 2) + 1, -m, m)


def maximos_reais(rede, X, folga):
    """por camada, o maior valor de cada neurônio em X, com folga"""
    return [f[1].reshape(-1, c["saidas"]).max(0) * folga for f, c in zip(quant.passa_float(rede, X), rede["camadas"])]


def sensibilidade(rede, X, lam=1e-3, real=True):
    """V[camada][neurônio]: o quadrado do erro da saída, médio em X, por unidade de variância do erro de
    arredondamento dos pesos do neurônio. Vem da derivada exata da rede (na convolução, somada nas posições).
    Se os erros fossem independentes, seria o traço de H = média de t t', com t a derivada da saída em
    relação aos pesos. Com o erro realimentado (`real`), cada peso corrige os que já foram fixados, e o que
    sobra é a soma dos quadrados da diagonal de Cholesky de H: as variâncias condicionais"""
    fl = quant.passa_float(rede, X)
    cam = rede["camadas"]
    V, g = [None] * len(cam), np.ones((len(X), 1, cam[-1]["saidas"]))
    for l in range(len(cam) - 1, -1, -1):
        c, e = cam[l], fl[l][0]
        pos = c.get("posicoes", 1) or 1
        g = g.reshape(len(X), pos, c["saidas"])
        if c["ativacao"] == "relu":
            g = g * (fl[l][1].reshape(g.shape) > 0)
        t = np.einsum("npj,npk->njk", g, e)
        if real:
            V[l] = np.zeros(c["saidas"])
            for j in range(c["saidas"]):
                H = t[:, j].T @ t[:, j] / len(X)
                tr = np.trace(H)
                if tr > 0:
                    o = np.argsort(np.diag(H))                         # o último a ser fixado paga a variância condicional
                    H = H[np.ix_(o, o)] + lam * np.diag(np.diag(H)[o]) + np.eye(len(H)) * tr / len(H) * 1e-9
                    V[l][j] = (np.diag(np.linalg.cholesky(H)) ** 2).sum()
        else:
            V[l] = (t ** 2).sum(2).mean(0)
        ge = g @ c["W"]                                                # [vetor, posição, entrada]
        pre = c.get("preenche", 0)
        reg = np.zeros((len(X), c["lidas"] + 2 * pre))
        for p in range(pos):
            i = p * c.get("passo", 0)
            reg[:, i:i + c["entradas"]] += ge[:, p]
        g = reg[:, pre:pre + c["lidas"]]
    return V


def reparte(rede, V, cabe, grupo=1, L=1, Emax=2, minimo=3, maximo=16):
    """a largura de cada neurônio que minimiza a soma dos erros V m**2 4**-WB com `cabe` palavras de L dígitos:
    a derivada por palavra é a mesma em todos (multiplicador de Lagrange). `grupo` neurônios seguidos, na ordem
    de `ordem`, têm a mesma largura. Devolve as ordens e as larguras"""
    alvo, ordem = [], []
    for c, v in zip(rede["camadas"], V):
        m = np.abs(c["W"]).max(1)
        a = 0.5 * np.log2(np.maximum(v * m ** 2 / (c["entradas"] + 2), 1e-30))
        o = np.argsort(-a) if c is not rede["camadas"][-1] else np.arange(len(a))
        ordem.append(o)
        a = a[o]
        alvo.append(np.concatenate([np.full(len(a[i:i + grupo]), 0.5 * np.log2(np.mean(4.0 ** a[i:i + grupo]))) for i in range(0, len(a), grupo)]))

    def larguras(x):
        return [np.clip(np.rint(a + x), minimo, maximo).astype(int) for a in alvo]

    def palavras(ws):
        return sum(int((w[::L] * (c["entradas"] + 2) + 3 * Emax).sum()) for w, c in zip(ws, rede["camadas"]))

    lo, hi = -60.0, 60.0
    for _ in range(60):
        x = (lo + hi) / 2
        lo, hi = (x, hi) if palavras(larguras(x)) <= cabe else (lo, x)
    return ordem, larguras(lo)


def permuta(rede, ordem):
    """a mesma rede com os neurônios de cada camada em outra ordem (e as entradas da camada seguinte junto)"""
    novas, ant = [], None
    for c, o in zip(rede["camadas"], ordem):
        c = dict(c)
        if ant is not None:
            n = len(ant)
            col = (np.arange(c["entradas"] // n)[:, None] * n + ant).ravel()
            c["W"] = c["W"][:, col]
            if c.get("preenche"):
                c["pad"] = np.asarray(c["pad"])[ant]
        c["W"], c["b"] = c["W"][o], c["b"][o]
        novas.append(c)
        ant = o
    return dict(rede, camadas=novas)


def monta(rede, faixa, WB, XB, G, M, FA=6, FO=4, eb=12, grupo=1, tau=0.5):
    """as camadas em inteiros, com os pesos reais (alvo) e já arredondados ao mais próximo. `faixa`: por
    camada, o máximo de cada neurônio. `WB`: por camada, a largura de cada neurônio. FA: bits de fração da
    entrada, FO: da saída, eb: bits inteiros da entrada (com sinal). S é o menor, por grupo, em que os pesos
    usam a palavra inteira e a ativação ainda cabe, com `tau` bits de peso cedidos à resolução da ativação; E = S - WB + 1 + G >= 1."""
    n = len(rede["camadas"])
    ant = np.full(rede["entradas"], 2.0 ** FA)
    qs = []
    for i, c in enumerate(rede["camadas"]):
        ultima, wb = i == n - 1, np.broadcast_to(np.asarray(WB[i]), (c["saidas"],)).astype(int)
        ch = c["passo"] if c.get("posicoes", 1) > 1 else 0
        esc = np.tile(ant[:ch], c["entradas"] // ch) if ch else ant[:c["entradas"]]
        W = c["W"] / esc
        cheio = (2.0 ** wb - 1) / np.maximum(np.abs(W).max(1), 1e-30)   # cj 2**S com a palavra cheia
        teto = np.full(c["saidas"], 2.0 ** FO) if ultima else (2.0 ** XB - 1) / np.maximum(faixa[i], 1e-9)
        ideal = np.floor(np.log2(cheio / teto)) if ultima else np.ceil(np.log2(cheio / teto) - tau)
        for k in range(0, len(ideal), grupo):
            ideal[k:k + grupo] = ideal[k:k + grupo].min() if ultima else np.ceil(np.median(ideal[k:k + grupo]))
        S = np.maximum(ideal, wb - G).astype(int)
        cj = teto if ultima else np.minimum(cheio / 2.0 ** S, teto)
        E = S - wb + 1 + G
        mb = 2.0 ** (wb + E) - 1
        b_real = np.abs(c["b"]) * 2.0 ** S / 2.0 ** M                  # o viés também tem de caber
        if not ultima:
            cj = np.minimum(cj, 0.98 * mb / np.maximum(b_real, 1e-30))
        assert not ultima or (b_real * cj < mb).all(), "o viés da saída não cabe: aumente M"
        alvo = W * cj[:, None] * 2.0 ** S[:, None]
        pad = np.clip(np.rint(c["pad"] * (ant[:ch] if ch else 1.0)), 0, 2 ** XB - 1) if c.get("preenche") else np.zeros(1)
        b = (c["b"] * cj * 2.0 ** S + 2.0 ** (S - 1)) / 2.0 ** M        # com o meio bit do arredondamento
        lim = np.hstack([np.repeat(2.0 ** wb[:, None] - 1, c["entradas"], 1), mb[:, None]])
        q = {"nome": c["nome"], "WB": wb, "S": S, "E": E, "G": G, "M": M, "XB": XB, "relu": not ultima, "cj": cj, "pad": pad,
             "alvo": np.hstack([alvo, b[:, None]]), "lim": lim, "FA": FA, "eb": eb,
             "c": {k: c.get(k, 0) for k in ("entradas", "saidas", "posicoes", "passo", "preenche", "lidas")}}
        q["c"]["posicoes"] = q["c"]["posicoes"] or 1
        q["W"] = impar(q["alvo"], lim)
        qs.append(q)
        ant = np.tile(cj, q["c"]["posicoes"])
    return qs


def monta_inteiro(rede, faixa, WB, XB, S, M, FA=6, FO=6, eb=12):
    """o mesmo para pesos inteiros de WB bits, um produto por ciclo (planes_mac.v). S é um só para as camadas
    com ReLU: a escala de cada neurônio absorve o que o deslocamento por camada fazia, e o deslocador vira fio.
    A última camada tem o seu, porque a saída é outra porta"""
    n = len(rede["camadas"])
    ant = np.full(rede["entradas"], 2.0 ** FA)
    qs = []
    m = 2.0 ** (WB - 1) - 1
    for i, c in enumerate(rede["camadas"]):
        ultima = i == n - 1
        ch = c["passo"] if c.get("posicoes", 1) > 1 else 0
        esc = np.tile(ant[:ch], c["entradas"] // ch) if ch else ant[:c["entradas"]]
        W = c["W"] / esc
        tudo = np.maximum(np.abs(W).max(1), np.abs(c["b"]) / 2.0 ** M)
        cheio = m / np.maximum(tudo, 1e-30)
        if ultima:
            s = int(np.floor(np.log2(cheio.min() / 2.0 ** FO)))
            cj = np.full(c["saidas"], 2.0 ** FO)
        else:
            s, cj = S, np.minimum(cheio / 2.0 ** S, (2.0 ** XB - 1) / np.maximum(faixa[i], 1e-9))
        b = (c["b"] * cj * 2.0 ** s + 2.0 ** (s - 1)) / 2.0 ** M
        q = {"nome": c["nome"], "WB": np.full(c["saidas"], WB), "S": np.full(c["saidas"], s), "M": M, "XB": XB, "relu": not ultima, "cj": cj,
             "pad": np.clip(np.rint(c["pad"] * (ant[:ch] if ch else 1.0)), 0, 2 ** XB - 1) if c.get("preenche") else np.zeros(1), "d": 1,
             "alvo": np.hstack([W * cj[:, None] * 2.0 ** s, b[:, None]]), "FA": FA, "eb": eb,
             "c": {k: c.get(k, 0) for k in ("entradas", "saidas", "posicoes", "passo", "preenche", "lidas")}}
        q["lim"] = np.full(q["alvo"].shape, m)
        q["c"]["posicoes"] = q["c"]["posicoes"] or 1
        q["W"] = np.clip(np.rint(q["alvo"]), -m, m)
        qs.append(q)
        ant = np.tile(cj, q["c"]["posicoes"])
    return qs


def entradas(q, a):
    """[vetor, posição, entradas + 1]: a janela e a constante do viés"""
    e = quant.janelas(a, q["c"], q["pad"])
    return np.concatenate([e, np.full(e.shape[:2] + (1,), 2.0 ** q["M"])], 2)


def limita(y, q):
    if not q["relu"]:
        return y
    y = np.maximum(y, 0)
    m = 2 ** q["XB"]
    return np.where(y >= m, np.maximum(np.mod(y, m), 0) % (m // 8) + 7 * (m // 8), y)


PORTA = 6                      # bits de fração da porta de entrada, os da NPU de hoje (18 bits, 1/64)


def entrada_fixa(X, FA, eb=12, porta=None):
    """a entrada como chega na porta, e sem os bits de baixo que a rede não usa (FA de fração ficam)"""
    porta = PORTA if porta is None else porta
    x = np.clip(np.rint(X * 2.0 ** porta), -2 ** (eb - 1 + porta), 2 ** (eb - 1 + porta) - 1)
    return np.floor(x / 2.0 ** (porta - FA))


def passa(qs, X, guarda=False, inteiros=False):
    """a saída, em unidades da rede [vetor, saídas]"""
    a = X if inteiros else entrada_fixa(X, qs[0]["FA"], qs[0]["eb"])
    fora = []
    for q in qs:
        e = entradas(q, a)
        y = limita(np.floor((e @ q["W"].T) / 2.0 ** q["S"]), q)
        fora.append(e)
        a = y.reshape(len(a), -1)
    y = a if inteiros else a / np.tile(qs[-1]["cj"], qs[-1]["c"]["posicoes"])
    return (y, fora) if guarda else y


def realimenta(real, H, lim, varre=40, L=None, d=2):
    """os inteiros (d = 1) ou os ímpares (d = 2) em [-lim, lim] que minimizam (w - real)' H (w - real): realimentação do erro, um peso
    por vez na ordem da energia das entradas, e depois descida por coordenadas"""
    n = len(real)
    L = np.linalg.inv(H) if L is None else L.copy()
    w, W = real.copy(), np.zeros(n)
    dg = np.diag(H)
    for k in np.argsort(-dg):
        W[k] = min(max(d * np.floor(w[k] / d + (0.5 if d == 1 else 0)) + (d == 2), -lim[k]), lim[k])
        linha, d_ = L[k].copy(), L[k, k]
        w -= (w[k] - W[k]) / d_ * linha
        L -= np.outer(linha, linha) / d_
        L[k, :] = 0
        L[:, k] = 0
        L[k, k] = 1.0
    G = H @ (W - real)
    for _ in range(varre * n):
        sobe = np.where(W + d <= lim, 2 * d * G + d * d * dg, np.inf)
        desce = np.where(W - d >= -lim, -2 * d * G + d * d * dg, np.inf)
        a, b = sobe.argmin(), desce.argmin()
        k, s, g = (a, d, sobe[a]) if sobe[a] < desce[b] else (b, -d, desce[b])
        if g >= -1e-9 * abs(dg[k]):
            break
        W[k] += s
        G += s * H[k]
    return W


def por_camadas(rede, qs, X, peso, lam=1e-3, margem=0.15, max_linhas=16000, semente=0, varre=5):
    """arredonda camada a camada. Para cada neurônio, com as entradas JÁ quantizadas das camadas anteriores:
    (1) o vetor real de pesos que melhor repõe a soma da rede de referência (mínimos quadrados, puxado para
    os pesos originais com força lam); (2) os inteiros por realimentação do erro. Vetores em que o neurônio
    está bem desligado (abaixo de -margem do seu máximo) pesam pouco: a ReLU os zera."""
    rng = np.random.default_rng(semente)
    fl = quant.passa_float(rede, X)
    a = entrada_fixa(X, qs[0]["FA"], qs[0]["eb"])
    for i, q in enumerate(qs):
        c = rede["camadas"][i]
        e = entradas(q, a)
        N, Pn, ni = e.shape
        E = e.reshape(-1, ni)
        z = quant.janelas(X if i == 0 else fl[i - 1][1], q["c"], c["pad"])
        z = (z @ c["W"].T + c["b"]).reshape(-1, q["c"]["saidas"])
        w = np.repeat(peso, Pn)
        if len(E) > max_linhas:
            s = rng.choice(len(E), max_linhas, replace=False)
            Es, zs, ws = E[s], z[s], w[s]
        else:
            Es, zs, ws = E, z, w
        alvo = zs * q["cj"] * 2.0 ** q["S"] + 2.0 ** (q["S"] - 1)          # a soma, em unidades do acumulador
        for j in range(len(q["W"])):
            t = alvo[:, j]
            om = ws * np.where(zs[:, j] > -margem * max(zs[:, j].max(), 1e-9), 1.0, 1e-3) if q["relu"] else ws
            Ew = Es * om[:, None]
            H = Ew.T @ Es
            H += lam * np.diag(np.diag(H)) + np.eye(ni) * (np.trace(H) / ni * 1e-12)
            w0 = q["alvo"][j]
            L = np.linalg.inv(H)
            real = w0 + L @ (Ew.T @ (t - Es @ w0))
            q["W"][j] = realimenta(real, H, q["lim"][j], varre, L, q.get("d", 2))
        a = limita(np.floor((e @ q["W"].T) / 2.0 ** q["S"]), q).reshape(N, -1)
    return qs


def digitos(qs):
    """os dígitos guardados: por linha, WB planos das entradas e WB + E do viés"""
    return sum(int(((q["c"]["entradas"] + 1) * q["WB"] + q["E"]).sum()) for q in qs)


def erros(rede, qs, dominios, lim=2047):
    r = {}
    for n, X in dominios.items():
        y = quant.passa_float(rede, X)[-1][1]
        ok = (np.abs(y) < lim).all(1)
        e = np.abs(passa(qs, X) - y)[ok]
        r[n] = (float(e.mean()), float(e.max()))
    return r


def texto(e):
    return "  ".join("%s %.3f/%.2f" % (n, *v) for n, v in e.items())
