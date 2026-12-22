"""Gera a NPU de planos de bit de uma rede quantizada por planos.py: net.v, memórias, testbench e siena.json.

    gera(qs, saida, nome, L, DA, vetores)

O gerador só calcula constantes (tabelas por camada) e conteúdo de memória; a lógica está em rtl/. Três
coisas ele prova por conta própria, e para se não conseguir:
  - a largura do acumulador: aritmética intervalar sobre TODAS as entradas possíveis da porta, plano a
    plano; nenhum valor lido do acumulador passa dela
  - a comparação parcial do fim de posição: o subconjunto de bits escolhido separa o fim de posição de todos
    os outros fins de grupo da camada
  - a ocupação da memória de ativações: nenhuma palavra viva é escrita por outra
"""
import itertools
import json
import math
import pathlib
import shutil
import sys

import numpy as np

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(AQUI))
import planos as P  # noqa: E402

MODULOS = ["planes_fseq.v", "planes_lane.v", "planes_rom.v", "planes_ram2.v", "planes_out.v"]


def hexa(v, bits):
    return format(int(v) & ((1 << bits) - 1), "0%dx" % ((bits + 3) // 4))


def tabela(vals, bits, total=None):
    """uma tabela em parâmetro: a entrada i em [i*bits +: bits]"""
    x = sum((int(v) & ((1 << bits) - 1)) << (i * bits) for i, v in enumerate(vals))
    return "%d'h%x" % (bits * len(vals), x)


def digito(W, p):
    """o dígito p de um ímpar em dígitos +-1, como bit: 1 é +1. Não vale abaixo do último plano"""
    return (W >> (p + 1)) & 1


def codigo(W, planos):
    """os bits guardados: b_i com W = soma (2 b_i - 1) 2**i, logo b = (W + 2**planos - 1) / 2. `planos` por linha"""
    W = np.asarray(W, dtype=np.int64)
    planos = np.asarray(planos, dtype=np.int64).reshape((-1,) + (1,) * (W.ndim - 1))
    b = (W + 2 ** planos - 1) // 2
    assert ((2 * b - (2 ** planos - 1)) == W).all() and (b >= 0).all() and (b < 2 ** planos).all(), "peso fora do formato"
    return b


def fluxo(qs, L):
    """as palavras de L dígitos, na ordem em que a NPU as lê, e a primeira palavra de cada camada. Cada plano
    começa pela marca, e os planos só de viés têm duas (planes_fseq.v)"""
    palavras, inicio = [], []
    for q in qs:
        inicio.append(len(palavras))
        no, ni = q["W"].shape[0], q["c"]["entradas"]
        assert (q["E"] >= 1).all() and ni >= 3, "o sequenciador pede E >= 1 e três entradas ou mais"
        cx, cb = codigo(q["W"][:, :ni], q["WB"]), codigo(q["W"][:, ni], q["WB"] + q["E"])
        ng = -(-no // L)
        for g in range(ng):
            linhas = list(range(g * L, min(no, (g + 1) * L)))
            wb, e = {int(q["WB"][r]) for r in linhas}, {int(q["E"][r]) for r in linhas}
            assert len(wb) == len(e) == 1, "as faixas de um grupo têm a mesma largura"
            wb, e = wb.pop(), e.pop()
            junta = lambda v: sum(int(v[r]) << (r - g * L) for r in linhas)      # noqa: E731
            for p in range(wb + e):
                if p < wb:
                    palavras.append(int(p == wb - 1))
                    palavras += [junta((cx[:, k] >> p) & 1) for k in range(ni)]
                else:
                    palavras += [int(p == wb + e - 1), int(g == ng - 1)]
                palavras.append(junta((cb >> p) & 1))
    return palavras, inicio


def fluxo_inteiro(qs, L):
    """o mesmo com o peso inteiro: por grupo, a marca de fim de janela, uma palavra por entrada e o viés"""
    palavras, inicio = [], []
    for q in qs:
        inicio.append(len(palavras))
        wb, no, W = int(q["WB"][0]), q["W"].shape[0], q["W"].astype(np.int64)
        ng = -(-no // L)
        for g in range(ng):
            linhas = range(g * L, min(no, (g + 1) * L))
            palavras.append(int(g == ng - 1))
            palavras += [sum((int(W[r, k]) & ((1 << wb) - 1)) << ((r - g * L) * wb) for r in linhas) for k in range(W.shape[1])]
    return palavras, inicio


def limite_inteiro(qs, eb):
    """os bits da soma com o peso inteiro: basta o valor final caber (a conta é módulo 2**bits)"""
    q0 = qs[0]
    lo = np.full(q0["c"]["lidas"], -2.0 ** (eb - 1 + q0["FA"]))
    hi = np.full(q0["c"]["lidas"], 2.0 ** (eb - 1 + q0["FA"]) - 1)
    maior = 0.0
    for q in qs:
        c, ni = q["c"], q["c"]["entradas"]
        lado = np.tile(q["pad"], c["preenche"] // len(q["pad"])) if c["preenche"] else np.zeros(0)
        L_, H_ = np.r_[lado, lo[:c["lidas"]], lado], np.r_[lado, hi[:c["lidas"]], lado]
        Wp, Wn, b = np.maximum(q["W"][:, :ni], 0), np.minimum(q["W"][:, :ni], 0), q["W"][:, ni] * 2.0 ** q["M"]
        yl, yh = [], []
        for p in range(c["posicoes"]):
            a, z = L_[p * c["passo"]:p * c["passo"] + ni], H_[p * c["passo"]:p * c["passo"] + ni]
            yl.append(Wp @ a + Wn @ z + b)
            yh.append(Wp @ z + Wn @ a + b)
        yl, yh = np.concatenate(yl), np.concatenate(yh)
        maior = max(maior, -yl.min(), yh.max() + 1)
        s = 2.0 ** np.tile(q["S"], c["posicoes"])
        lo, hi = np.zeros(len(yl)), np.clip(np.floor(yh / s), 0, 2.0 ** q["XB"] - 1)
    return math.ceil(math.log2(maior)) + 1


def limites(qs, eb):
    """aritmética intervalar: o maior e o menor valor do acumulador no fim de cada plano, para toda entrada da
    porta. É só aí que o valor é lido (o deslocamento do plano seguinte, a ReLU, a saída): no meio do plano a
    soma pode dar a volta no registrador, porque a conta é módulo 2**bits e a volta se desfaz até o fim"""
    q0 = qs[0]
    lo = np.full(q0["c"]["lidas"], -2.0 ** (eb - 1 + q0["FA"]))
    hi = np.full(q0["c"]["lidas"], 2.0 ** (eb - 1 + q0["FA"]) - 1)
    pior = [0.0, 0.0]
    for q in qs:
        c, ni, G = q["c"], q["c"]["entradas"], 2.0 ** q["G"]
        lado = np.tile(q["pad"], c["preenche"] // len(q["pad"])) if c["preenche"] else np.zeros(0)
        L_, H_ = np.r_[lado, lo[:c["lidas"]], lado], np.r_[lado, hi[:c["lidas"]], lado]
        cx, cb = codigo(q["W"][:, :ni], q["WB"]), codigo(q["W"][:, ni], q["WB"] + q["E"])
        ylo, yhi = [], []
        for p in range(c["posicoes"]):
            a, b = L_[p * c["passo"]:p * c["passo"] + ni], H_[p * c["passo"]:p * c["passo"] + ni]
            alo, ahi = np.zeros(len(cb)), np.zeros(len(cb))
            for pl in range(int((q["WB"] + q["E"]).max())):
                vivo, com_x = pl < q["WB"] + q["E"], pl < q["WB"]
                nlo, nhi = np.floor(alo / 2), np.floor(ahi / 2)
                s = 2.0 * ((cx >> pl) & 1) - 1
                dl = np.where(s > 0, a, -b) * G * com_x[:, None]
                dh = np.where(s > 0, b, -a) * G * com_x[:, None]
                cl, ch = nlo[:, None] + np.cumsum(dl, 1), nhi[:, None] + np.cumsum(dh, 1)
                sb = (2.0 * ((cb >> pl) & 1) - 1) * 2.0 ** q["M"] * G
                alo, ahi = np.where(vivo, cl[:, -1] + sb, alo), np.where(vivo, ch[:, -1] + sb, ahi)
                pior = [min(pior[0], alo.min()), max(pior[1], ahi.max())]
            ylo.append(alo)
            yhi.append(ahi)
        ylo, yhi = np.concatenate(ylo), np.concatenate(yhi)
        if q["relu"]:
            m = 2.0 ** q["XB"] - 1
            lo, hi = np.maximum(ylo, 0) * 0, np.where(yhi > m, m, np.maximum(yhi, 0))
        else:
            lo, hi = ylo, yhi
    bits = max(math.ceil(math.log2(-pior[0])), math.ceil(math.log2(pior[1] + 1))) + 1
    return bits, pior, (lo.min(), hi.max())


def mascara(alvo, outros, bits):
    """o menor conjunto de bits em que, para cada par (alvo[i], outros[i]), nenhum dos outros é igual ao alvo"""
    dif = {a ^ o for a, os in zip(alvo, outros) for o in os}
    dif.discard(0)
    if not dif:
        return 0
    uteis = [b for b in range(bits) if any(d >> b & 1 for d in dif)]
    for n in range(1, len(uteis) + 1):
        for comb in itertools.combinations(uteis, n):
            m = sum(1 << b for b in comb)
            if all(d & m for d in dif):
                return m
    raise SystemExit("não há máscara")


# realimentações primitivas (registro que desloca para cima; o bit novo é o XOR dos bits em T)
TAPS = {2: (2, 1), 3: (3, 2), 4: (4, 3), 5: (5, 3), 6: (6, 5), 7: (7, 6), 8: (8, 6, 5, 4), 9: (9, 5), 10: (10, 7), 11: (11, 9),
        12: (12, 6, 4, 1), 13: (13, 4, 3, 1), 14: (14, 5, 3, 1)}


def taps(n):
    return sum(1 << (t - 1) for t in TAPS[n])


def orbita(n, s0=1, xnor=0):
    """os 2**n - 1 estados, a partir de s0. Com xnor=1 a sequência é a complementada, que contém o zero"""
    t, m, s, fora = taps(n), (1 << n) - 1, s0, []
    for _ in range(m):
        fora.append(s)
        s = ((s << 1) & m) | (bin(s & t).count("1") & 1 ^ xnor)
    assert s == s0 and len(set(fora)) == m, "realimentação não primitiva"
    return fora


def inicio_proximo(n, saltos, xnor=0):
    """o estado inicial s0 em que os estados a `saltos` passos de s0 diferem dele no menor número de bits.
    Com um salto só, sempre há s0 com 1 bit: (A**T + I) s0 = e tem solução, porque A**T + I é invertível no
    corpo gerado por A quando T não é múltiplo do período"""
    o = orbita(n, 1 - xnor, xnor)
    m = len(o)
    saltos = [t % m for t in saltos if t % m]
    if not saltos:
        return 0, o
    def custo(i):
        x = 0
        for t in saltos:
            x |= o[i] ^ o[(i + t) % m]
        return bin(x).count("1") + xnor * bin(o[i]).count("1")        # um bit que parte de 1 custa um inversor
    i = min(range(m), key=custo)
    return custo(i), o[i:] + o[:i]


def bits_de(n):
    return max(1, int(n).bit_length())


def c_(val, b):
    return "%d'd%d" % (b, val % (1 << b))


def tab(usados, bits, SB, nome="s"):
    """uma tabela indexada pelo estado da janela, em equações. `usados`: {estado: valor}; nos outros estados
    a tabela não é olhada, e cada bit vira função do menor conjunto de bits do estado que o explica"""
    n, fora = 1 << SB, []
    for b in reversed(range(bits)):
        col = {c: (v >> b) & 1 for c, v in usados.items()}
        for m in sorted(range(n), key=lambda m: (bin(m).count("1"), m)):
            f = {}
            if all(f.setdefault(c & m, v) == v for c, v in col.items()):
                break
        uns, zeros = [k for k, v in f.items() if v], [k for k, v in f.items() if not v]
        if not uns or not zeros:
            fora.append("1'b1" if uns else "1'b0")
            continue
        nega = len(uns) > len(zeros)
        termo = lambda k: "(" + " & ".join(("" if k >> i & 1 else "~") + nome + "[%d]" % i for i in range(SB) if m >> i & 1) + ")"  # noqa: E731
        fora.append(("~(%s)" if nega else "(%s)") % " | ".join(termo(k) for k in (zeros if nega else uns)))
    return "{%s}" % ", ".join(fora) if bits > 1 else fora[0]


def fatias(SL, xnor=0):
    """os códigos das fatias (LFSR) e o mapa código -> fatia, com os códigos sem uso copiando um vizinho. O
    início da órbita é o que enche melhor os muxes de 4 do primeiro nível"""
    HB = next(b for b in range(2, 12) if (1 << b) - 1 >= SL)
    o = orbita(HB, 1 - xnor, xnor)
    def custo(i):
        us = [o[(i + j) % len(o)] for j in range(SL)]
        return min(len({c & ~((1 << a) | (1 << b)) for c in us}) for a in range(HB) for b in range(a))
    i = min(range(len(o)), key=custo)
    cod = [o[(i + j) % len(o)] for j in range(SL)]
    mapa = {c: j for j, c in enumerate(cod)}
    for b in range(HB):
        for c in range(1 << HB):
            if c not in mapa and c ^ (1 << b) in mapa:
                mapa[c] = mapa[c ^ (1 << b)]
    return HB, cod, [mapa.get(c, 0) for c in range(1 << HB)]


def fseq(qs, L, DA):
    """as constantes e as marcas de planes_fseq.v"""
    NL = len(qs)
    no = [q["W"].shape[0] for q in qs]
    ni, pre, pos, passo = ([q["c"][k] for q in qs] for k in ("entradas", "preenche", "posicoes", "passo"))
    NI0 = qs[0]["c"]["lidas"]
    inteiro = qs[0].get("d", 2) == 1
    palavras, inicio = (fluxo_inteiro if inteiro else fluxo)(qs, L)
    T, per = len(palavras), (1 << DA) - 1
    volta = [l for l in range(NL) if pos[l] > 1]
    dist, linha = inicio_proximo(DA, [inicio[l] for l in volta], 1)
    SL = -(-T // per)
    HB, cod, mapa = fatias(SL, 1)
    ini, n = [], 0
    for l, q in enumerate(qs):
        ini.append(n)
        n += q["c"]["lidas"] + 2 * pre[l]
        assert l == 0 or q["c"]["lidas"] == pos[l - 1] * no[l - 1], "a camada não lê a saída inteira da anterior"
        assert (pos[l] - 1) * passo[l] + ni[l] == q["c"]["lidas"] + 2 * pre[l], "a última janela não acaba no fim da região"
    AA = next(a for a in range(3, 15) if (1 << a) - 1 >= n + 1)
    ob = orbita(AA, 0, 1)
    val, mb, mr = [0] * (1 << AA), [0] * (1 << AA), [0] * (1 << AA)
    pula = any(pre)
    tq = []
    for l, q in enumerate(qs):
        tam, st = q["c"]["lidas"] + 2 * pre[l], (passo[l] if pos[l] > 1 else ni[l])
        for i in range(pre[l]):
            for j in (i, pre[l] + q["c"]["lidas"] + i):
                val[ob[ini[l] + j]], mr[ob[ini[l] + j]] = int(q["pad"][i % len(q["pad"])]), 1
        marca = [int(st == 1 or i % st == st - 2) for i in range(tam)]
        for i in range(tam):
            mb[ob[ini[l] + i]] = marca[i]
        if not pula and pos[l] > 1:                                    # sem preenchimento na rede, mr marca o fim da região
            mr[ob[ini[l] + tam - 2]] = 1
        # o circuito, plano a plano: a palavra presente no ciclo 0 é a da base, e volta no ciclo 1
        for p in range(pos[l]):
            ve = [p * st + max(t - 1, 0) for t in range(ni[l] + 1)]    # palavra apresentada em t
            conta, visto = 0, []
            for t in range(1, ni[l] + 1):                              # na saída da memória em t: a de t - 1
                if marca[ve[t - 1]]:
                    visto.append((t, conta))
                    conta += 1
            assert visto[-1][0] == ni[l] and visto[0][0] == (st if pos[l] > 1 else ni[l]), "marcas fora do lugar"
            tq.append((l, visto[-1][1]))
            fim = mr[ob[ini[l] + ve[ni[l] - 1]]]
            um = len(visto) == 1
            assert (fim or um) == (p == pos[l] - 1), "a última janela não se distingue: precisa de outra marca"
    alvo = {}
    for l, v in tq:
        assert alvo.setdefault(l, v) == v
    esc = [ini[l] + pre[l] for l in range(NL)] + [n]
    YB = next(b for b in range(2, 12) if (1 << b) - 1 >= NL)
    yo = orbita(YB, 0, 1)
    QB = bits_de(max(max(alvo.values()), 1))
    FB = 2 if L == 1 and not inteiro else max(3, bits_de(L - 1) + 1)
    fl = lambda i: i                          # noqa: E731
    IL = ob[esc[0] + NI0 - 1]
    ILM = mascara([IL], [[ob[esc[0] + i] for i in range(NI0 - 1)]], AA)
    t = lambda f, b, ls=range(NL): tab({yo[l]: f(l) for l in ls}, b, YB, "s")     # noqa: E731
    par = [("YB", YB), ("QB", QB), ("DA", DA), ("HB", HB), ("AA", AA), ("FB", FB), ("WHOLE", int(inteiro)), ("HAS_SKIP", int(pula)), ("HAS_BACK", int(bool(volta))),
           ("TY", c_(taps(YB), YB)), ("TW", c_(taps(DA), DA)), ("TH", c_(taps(HB), HB)), ("TA", c_(taps(AA), AA)),
           ("PR0", c_(linha[0], DA)), ("PRL", c_(linha[-1], DA)), ("PS0", c_(cod[0], HB)), ("A0", c_(ob[esc[0]], AA)),
           ("W0", c_(ob[esc[1]], AA)), ("ILAST", c_(IL, AA)), ("ILASTM", c_(ILM, AA)), ("FF", c_(fl(L - 1), FB))]
    tabelas = [("y", "s"), ("t_q", t(lambda l: alvo[l], QB)), ("t_prs", t(lambda l: linha[inicio[l] % per], DA, volta or [0])),
               ("t_pss", t(lambda l: cod[inicio[l] // per], HB, volta or [0])), ("t_ll", t(lambda l: int(l == NL - 1), 1)),
               ("t_fl", t(lambda l: fl((no[l] - 1) % L), FB))]
    ciclos = 2 * NI0 + 1 + 2 * 1
    for l, q in enumerate(qs):
        g = -(-no[l] // L)
        porg = np.full(g, ni[l] + 3) if inteiro else q["WB"][::L] * (ni[l] + 2) + 3 * q["E"][::L]
        ciclos += pos[l] * int(porg.sum() + 4 * g + ((g - 1) * L + (no[l] - 1) % L + 1))
    return {"modulo": "planes_fseq", "par": par, "tabelas": tabelas, "SB": YB, "WA": HB + DA, "AA": AA, "SL": SL, "FB": FB,
            "onde": lambda n: (linha[n % per], n // per), "mapa": mapa, "palavras": palavras, "ciclos": ciclos,
            "conteudo": val, "marcas": (mb, mr), "volta": dist}


def gera(qs, saida, nome, L=1, DA=11, vetores=None, eb=12):
    """escreve o circuito em `saida`; `vetores`: entradas inteiras da porta (12 + 6 bits). Devolve um resumo"""
    saida = pathlib.Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    G, M, XB, FA = (qs[0].get(k, 0) for k in ("G", "M", "XB", "FA"))
    XW = max(eb + FA, XB + 1)
    inteiro = qs[0].get("d", 2) == 1
    if inteiro:
        AB, faixa_y = limite_inteiro(qs, eb), (0, 0)
        AB = max(AB, XB + 1 + int(qs[0]["S"][0]))
    else:
        AB, pior, faixa_y = limites(qs, eb)
        AB = max(AB, XB + 1 + G)
    OB = AB - int(qs[-1]["S"][0]) if inteiro else AB
    seq = fseq(qs, L, DA)
    palavras, SL = seq["palavras"], seq["SL"]
    larg = [sorted(set(q["WB"].tolist())) for q in qs]
    v = ["`timescale 1ns / 1ps", "// " + "=" * 72 + " //",
         "// Module Name: net_%s" % nome,
         "// Description: Written by experiments/limite_npu/gera.py: do not edit.",
         "//              %s NPU with the network fixed in memory: %d lane%s, %d-bit" % (
             "One-product-per-lane" if inteiro else "Bit-plane", L, "" if L == 1 else "s", XB),
         "//              activations, %d-bit sums, %d weight words of %d." % (AB, len(palavras), L),
         "//              Weight bits per layer: %s." % ", ".join("%d" % w[0] if len(w) == 1 else "%d to %d" % (w[0], w[-1]) for w in larg),
         "// " + "=" * 72 + " //",
         "module net_%s (" % nome,
         "    input                  clk,", "    input                  rst,", "    input                  x_valid,",
         "    input  signed   [%d:0] x_data," % (eb + P.PORTA - 1),
         "    output                 x_ready,", "    output                 y_valid,",
         "    output          [%d:0] y_data," % (OB - 1), "    output                 done", ");"]
    v += topo(seq, L, XW, XB, AB, G, M, FA, eb, DA, qs[-1]["W"].shape[0] > 1 and L > 1,
              (int(qs[0]["WB"][0]), int(qs[0]["S"][0]), int(qs[-1]["S"][0])) if inteiro else None)
    escreve(qs, saida, nome, L * int(qs[0]["WB"][0]) if inteiro else L, DA, v, seq, XW, vetores, eb, OB, inteiro)
    return {"AB": AB, "XW": XW, "T": len(palavras), "cabe": ((1 << DA) - 1) * SL, "SL": SL, "ciclos": seq["ciclos"], "AA": seq["AA"],
            "voltas": seq["volta"], "faixa_y": [float(x) for x in faixa_y]}


def inst(mod, nm, par, por):
    r = ["    %s #(" % mod] + ["        .%s(%s)%s" % (a, b, "," if i < len(par) - 1 else "") for i, (a, b) in enumerate(par)]
    r += ["    ) %s (" % nm] + ["        .%s(%s)%s" % (a, b, "," if i < len(por) - 1 else "") for i, (a, b) in enumerate(por)]
    return r + ["    );", ""]


def topo(seq, L, XW, XB, AB, G, M, FA, eb, DA, multi, inteiro=None):
    """o corpo do módulo da rede"""
    WA, AA, FB, SL = (seq[k] for k in ("WA", "AA", "FB", "SL"))
    LG = bits_de(L - 1)
    LW = L * inteiro[0] if inteiro else L
    faixa_l = "f_lane[%d:0]" % (LG - 1) if L > 1 else "1'b0"
    marca = "rb" if FB == 2 else "ra"
    entra = "x_data[%d:%d]" % (eb + P.PORTA - 1, P.PORTA - FA)
    if XW > eb + FA:
        entra = "{{%d{x_data[%d]}}, %s}" % (XW - eb - FA, eb + P.PORTA - 1, entra)
    assert XW + 2 <= 20, "as marcas não cabem na palavra de 20 bits"
    v = ["    wire [%d:0] pw;" % (WA - 1), "    wire [%d:0] rp, wp;" % (AA - 1),
         "    wire en, sh, isb, clip, wr, clr, last_layer;", "    wire [%d:0] f_lane;" % (FB - 1),
         "    wire [%d:0] w;" % (LW - 1), "    wire [%d:0] ra, rb;                // {marks, activation}" % (XW + 1),
         "    wire [%d:0] y;" % (XB - 1), "    wire [%d:0] acc;" % (L * AB - 1), "    wire [%d:0] s;" % (seq["SB"] - 1), ""]
    v += inst("planes_fseq", "u_seq", seq["par"],
              [("clk", "clk"), ("rst", "rst"), ("x_valid", "x_valid"), ("x_ready", "x_ready"), ("pw", "pw"), ("w0", "w[0]"), ("rp", "rp"),
               ("a_mb", "ra[%d]" % (XW + 1)), ("a_mr", "ra[%d]" % XW), ("wp", "wp"), ("b_mr", "rb[%d]" % XW), ("en", "en"), ("sh", "sh"),
               ("isb", "isb"), ("clip", "clip"), ("wr", "wr"), ("f_lane", "f_lane"), ("clr", "clr"), ("last_layer", "last_layer"),
               ("done", "done")] + seq["tabelas"])
    v += inst("planes_rom", "u_weights", [("L", LW), ("SL", SL), ("WA", WA), ("DA", DA), ("FILE", '"pesos.hex"'),
                                          ("MB", bits_de(max(1, SL - 1))), ("MAP", tabela(seq["mapa"], bits_de(max(1, SL - 1))))],
              [("clk", "clk"), ("addr", "pw"), ("w", "w")])
    zeros = "" if XW == XB else "%d'd0, " % (XW - XB)
    v += inst("planes_ram2", "u_act", [("XB", XW + 2), ("AA", AA), ("FILE", '"ativacoes.hex"')],
              [("clk", "clk"), ("a_addr", "rp"), ("a_we", "x_ready & x_valid"), ("a_din", "{ra[%d:%d], %s}" % (XW + 1, XW, entra)),
               ("a_dout", "ra"), ("b_addr", "wp"), ("b_we", "wr & ~last_layer"), ("b_din", "{%s[%d:%d], %sy}" % (marca, XW + 1, XW, zeros)),
               ("b_dout", "rb")])
    v += ["// The activation, or the constant of the bias term, one cycle after the memory",
          "    reg [%d:0] x;" % (XW - 1), "    reg en1, en2, sh1, sh2, isb1;",
          "    always @(posedge clk) begin", "        en1  <= en & ~rst;", "        en2  <= en1 & ~rst;",
          "        sh1  <= sh;", "        sh2  <= sh1;", "        isb1 <= isb;",
          "        if (isb1) x <= %d'd%d;" % (XW, 1 << M), "        else      x <= ra[%d:0];" % (XW - 1), "    end", ""]
    limpa = "clr | (clip & acc[l*%d + %d] & ~last_layer)" % (AB, AB - 1)
    v += ["// Lanes", "    genvar l;", "    generate for (l = 0; l < %d; l = l + 1) begin : g_lane" % L]
    if inteiro:
        WB, S, Su = inteiro
        v += ["        planes_mac #(", "            .XB(%d)," % XW, "            .WB(%d)," % WB, "            .AB(%d)" % AB, "        ) u_lane (",
              "            .clk(clk),", "            .en(en2),", "            .clr(%s)," % limpa, "            .w(w[l*%d +: %d])," % (WB, WB),
              "            .x(x),", "            .acc(acc[l*%d +: %d])" % (AB, AB), "        );",
              "        assign top[l*%d +: %d] = acc[l*%d + %d +: %d];" % (AB - S, AB - S, AB, S, AB - S), "    end endgenerate", ""]
        v.insert(v.index("// Lanes"), "    wire [%d:0] top;                   // the sums without the bits below the activation" % (L * (AB - S) - 1))
        v += inst("planes_out", "u_out", [("L", L), ("FB", LG), ("AB", AB - S), ("XB", XB)], [("acc", "top"), ("f_lane", faixa_l), ("y", "y")])
        return v + ["    assign y_valid = wr & last_layer;",
                    "    assign y_data  = %s;" % ("acc[%s*%d + %d +: %d]" % (faixa_l, AB, Su, AB - Su) if multi else "acc[%d:%d]" % (AB - 1, Su)), "",
                    "endmodule", ""]
    v += ["        planes_lane #(", "            .XB(%d)," % XW, "            .AB(%d)," % AB, "            .G(%d)" % G,
          "        ) u_lane (", "            .clk(clk),", "            .en(en2),", "            .sh(sh2),", "            .clr(%s)," % limpa,
          "            .w(w[l]),", "            .x(x),", "            .acc(acc[l*%d +: %d])" % (AB, AB), "        );", "    end endgenerate", ""]
    v += inst("planes_out", "u_out", [("L", L), ("FB", LG), ("AB", AB), ("XB", XB)], [("acc", "acc"), ("f_lane", faixa_l), ("y", "y")])
    return v + ["    assign y_valid = wr & last_layer;",
                "    assign y_data  = %s;" % ("acc[%s*%d +: %d]" % (faixa_l, AB, AB) if multi else "acc[%d:0]" % (AB - 1)), "", "endmodule", ""]


def escreve(qs, saida, nome, L, DA, v, seq, XW, vetores, eb, AB, inteiro=False):
    """net.v, os módulos, as memórias, o testbench e o siena.json"""
    (saida / "net.v").write_text("\n".join(v), encoding="utf-8")
    (saida / "modules").mkdir(exist_ok=True)
    for velho in (saida / "modules").glob("*.v"):
        velho.unlink()
    modulos = [("planes_mac.v" if inteiro and m == "planes_lane.v" else m) for m in MODULOS]
    for m in modulos:
        shutil.copyfile(AQUI / "rtl" / m, saida / "modules" / m)
    linhas = [0] * (1 << DA)
    for n, pal in enumerate(seq["palavras"]):
        r, fatia = seq["onde"](n)
        linhas[r] |= pal << (fatia * L)
    (saida / "pesos.hex").write_text("\n".join(hexa(x, seq["SL"] * L) for x in linhas) + "\n")
    conteudo = [x | (a << (XW + 1)) | (b << XW) for x, a, b in zip(seq["conteudo"], *seq["marcas"])]
    (saida / "ativacoes.hex").write_text("\n".join(hexa(x, XW + 2) for x in conteudo) + "\n")
    if vetores is not None:
        vet = np.asarray(vetores, dtype=np.float64)
        y = referencia(qs, vet)
        (saida / "net_x.hex").write_text("\n".join(hexa(x, eb + P.PORTA) for x in vet.ravel()) + "\n")
        (saida / "net_y.hex").write_text("\n".join(hexa(x, AB) for x in y.ravel()) + "\n")
        tb = (RAIZ / "siena/templates/npu_fixed_tb.v.template").read_text(encoding="utf-8")
        tb = tb.replace("localparam NV = @NV@, NI = @NI@, NO = @NO@, XB = @XB@, NM = @NM@;",
                        "localparam NV = %d, NI = %d, NO = %d, XI = %d, XB = %d, NM = 1;" % (len(vet), vet.shape[1], y.shape[1], eb + P.PORTA, AB))
        tb = tb.replace("reg  signed [XB-1:0] x_data", "reg  signed [XI-1:0] x_data").replace("reg [XB-1:0] vx", "reg [XI-1:0] vx")
        tb = tb.replace("@NAME@", nome).replace("siena/npu_fixed.py", "experiments/limite_npu/gera.py")
        (saida / "net_tb.v").write_text(tb, encoding="utf-8")
    json.dump({"project": {"name": saida.name, "sources": ["modules/" + m for m in modulos] + ["net.v"], "top": "net_" + nome,
                           "testbench": "net_tb.v", "processors": []}, "ciclos": seq["ciclos"]}, open(saida / "siena.json", "w"), indent=1)


def referencia(qs, vet):
    """a saída em inteiros, com inteiros do Python (sem ponto flutuante): a resposta certa"""
    fora = []
    for x in vet.astype(np.int64).tolist():
        q0 = qs[0]
        a = [v >> (P.PORTA - q0["FA"]) for v in x]
        for q in qs:
            c, W = q["c"], q["W"].astype(np.int64)
            lado = [int(q["pad"][i % len(q["pad"])]) for i in range(c["preenche"])]
            e = np.array(lado + a[:c["lidas"]] + lado, dtype=object)
            y = []
            for p in range(c["posicoes"]):
                jan = e[p * c["passo"]:p * c["passo"] + c["entradas"]]
                for r in range(len(W)):
                    s = int(sum(int(w) * int(v) for w, v in zip(W[r, :-1], jan))) + (int(W[r, -1]) << q["M"])
                    s >>= int(q["S"][r])
                    if q["relu"]:
                        s = max(s, 0)
                        if s >> q["XB"]:
                            s = (s & ((1 << q["XB"]) - 1)) | (7 << (q["XB"] - 3))
                    y.append(s)
            a = y
        fora.append(a)
    return np.array(fora, dtype=object)
