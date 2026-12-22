"""Estimativa de ALMs do Cyclone V a partir da netlist do Yosys.

O Yosys conta meias células: não absorve no somador a lógica que o alimenta, e o Quartus absorve. Aqui a
netlist mapeada (synth_intel_alm) é empacotada com as regras do ALM (Cyclone V Device Handbook; resumo em
yosys/share/intel_alm/common/alm_sim.v):

  aritmético   metade de um ALM soma duas funções de até 4 entradas que partilham três: 5 entradas distintas
               por bit. As duas metades partilham dois pinos: 8 entradas distintas por ALM
  normal       um LUT6; ou dois LUT5 com 2 entradas em comum; LUT5 + LUT4 com 1 em comum; LUT5 + LUT3;
               dois LUT4
  registros    quatro por ALM

O resultado é uma estimativa; a calibração contra o Quartus está em results/calibra_alm.md.
"""
import collections


def empacota(mod):
    """mod: o módulo topo do JSON do Yosys (write_json). Devolve o dicionário das contagens"""
    luts, arit, ffs, usos = {}, [], [], collections.Counter()
    for nome, c in mod["cells"].items():
        t, con, dirs = c["type"], c["connections"], c.get("port_directions", {})
        saidas = {"Q", "SO", "CO"} if t.startswith("MISTRAL_") and t != "MISTRAL_M10K" else {
            p for p in con if dirs.get(p) == "output"}
        if t.startswith("MISTRAL_M10K") or t.startswith("MISTRAL_MLAB"):
            saidas = {p for p in con if p.startswith("B1DATA") or p == "Q"}
        for p, bits in con.items():
            if p not in saidas:
                for b in bits:
                    usos[b] += 1
        if t.startswith("MISTRAL_ALUT") and t != "MISTRAL_ALUT_ARITH":
            ent = frozenset(b for p, bs in con.items() if p != "Q" for b in bs if not isinstance(b, str))
            luts[con["Q"][0]] = ent
        elif t == "MISTRAL_NOT":
            luts[con["Q"][0]] = frozenset(b for b in con["A"] if not isinstance(b, str))
        elif t == "MISTRAL_ALUT_ARITH":
            arit.append(con)
        elif t == "MISTRAL_FF":
            ffs.append(con)
    for p in mod["ports"].values():
        if p["direction"] == "output":
            for b in p["bits"]:
                usos[b] += 1
    # os inversores soltos somem dentro de quem os usa
    inv = {q: next(iter(e)) for q, e in luts.items() if len(e) == 1}
    # absorção: cada operando do somador puxa o LUT que o gera, se só ele o usa e a célula comporta
    absorvidos, metades = set(), []
    for con in arit:
        ops = []
        for pino in ("A", "B"):
            b = con.get(pino, ["0"])[0]
            ops.append(frozenset() if isinstance(b, str) else frozenset([b]))
        extra = frozenset(b for p in ("C", "D0", "D1") for b in con.get(p, []) if not isinstance(b, str))
        if extra:                                        # somador/subtrator escolhido por um sinal: entra em B
            ops[1] = ops[1] | extra
        for i in (0, 1):
            mudou = True
            while mudou:
                mudou = False
                for b in list(ops[i]):
                    if b in luts and usos[b] == 1 and b not in absorvidos:
                        novo = (ops[i] - {b}) | luts[b]
                        outro = ops[1 - i]
                        if len(novo) <= 4 and len(novo | outro) <= 5:
                            ops[i] = novo
                            absorvidos.add(b)
                            mudou = True
                            break
        metades.append(ops[0] | ops[1])
    alm_arit = -(-len(metades) // 2)
    soltos = [e for q, e in luts.items() if q not in absorvidos and len(e) > 1]
    soltos += [e for q, e in luts.items() if q in inv and q not in absorvidos and usos[q] and _so_ff(q, ffs)]
    por = collections.defaultdict(list)
    for e in sorted(soltos, key=len, reverse=True):
        por[len(e)].append(e)
    alms = len(por[6])
    # LUT5: tenta outro LUT5 com 2 entradas comuns; depois um LUT4 com 1; depois um LUT3 ou menor
    l5, l4, l3 = por[5], por[4], por[3] + por[2] + por[1]
    usados4 = set()
    livres5 = list(l5)
    while livres5:
        a = livres5.pop()
        alms += 1
        k = max(range(len(livres5)), key=lambda i: len(a & livres5[i]), default=None)
        if k is not None and len(a & livres5[k]) >= 2:
            livres5.pop(k)
            continue
        k = next((i for i, e in enumerate(l4) if i not in usados4 and a & e), None)
        if k is not None:
            usados4.add(k)
        elif l3:
            l3.pop()
    alms += -(-(len(l4) - len(usados4) + len(l3)) // 2)
    logica = alm_arit + alms
    # registros: quem recebe o próprio LUT ou somador do ALM fica junto dele; os outros ocupam as vagas
    vagas = 4 * logica
    alm_ff = max(0, -(-(len(ffs) - vagas) // 4))
    return {"alms": logica + alm_ff, "alm_arit": alm_arit, "absorvidos": len(absorvidos), "ffs": len(ffs)}


def _so_ff(q, ffs):
    return any(c["DATAIN"][0] == q for c in ffs)
