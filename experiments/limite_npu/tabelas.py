"""Escreve as tabelas dos resultados: results/*.md e docs/limite_npu/tab_*.tex. Nenhum número é copiado à mão."""
import json
import pathlib

AQUI = pathlib.Path(__file__).resolve().parent
RES, DOC = AQUI / "results", AQUI.parents[1] / "docs/limite_npu"
C, E, J = (json.load(open(RES / f)) for f in ("circuitos.json", "erros.json", "jatos.json"))
DOM = ("pulsos", "ruido", "fase", "empilha", "caixa")


def n(x, casas=0):
    s = ("%." + str(casas) + "f") % x
    i, _, f = s.partition(".")
    i = i if len(i) <= 4 else i[:-3] + "\\," + i[-3:]
    return i + ("," + f if f else "")


def tex(nome, colunas, cab, linhas, legenda):
    t = ["\\begin{table}[H]\\centering\\small", "\\begin{tabular}{%s}" % colunas, "\\toprule", " & ".join("\\cab{%s}" % c for c in cab) + " \\\\", "\\midrule"]
    t += [l if l == "\\midrule" else l + " \\\\" for l in linhas]
    t += ["\\bottomrule", "\\end{tabular}", "\\caption{%s}" % legenda, "\\end{table}"]
    (DOC / nome).write_text("\n".join(t) + "\n", encoding="utf-8")


def tt(s):
    return "\\texttt{%s}" % s.replace("_", "\\_")


def lat(m):
    return m["intervalo"] / m["fmax_ecp5"]


ORDEM = ["base_tile_cnn_m1", "base_tile_cnn_m4", "base_tile_cnn_m16", None, "p8_L1", "p8_L8", "p10_L1", "p10_L1_estreita", "p10_L2", "p10_L4", "p10_L8",
         "p10_L16", "p15_L1", "p15_L8", None, "m14_L1", "m14_L2", "m14_L4", "m14_L8", "m14_L16", "m14_L32", "m18_L1", "m18_L4", "m18_L1_perto", "m18_L4_perto"]
assert all(k is None or C[k]["teste"] == "PASS" for k in ORDEM), "há circuito que não passou"
assert all(m.get("estresse", "PASS") == "PASS" for m in list(C.values()) + list(J.values())), "há circuito que não passou no teste duro"
assert all("estresse" in C[k] for k in ORDEM if k and not k.startswith("base")), "falta o teste duro"
NOME = {"base_tile_cnn_m1": "atual, 1 multiplicador", "base_tile_cnn_m4": "atual, 4 multiplicadores", "base_tile_cnn_m16": "atual, 16 multiplicadores"}
lin = []
for k in ORDEM:
    if k is None:
        lin.append("\\midrule")
        continue
    m = C[k]
    lin.append(" & ".join([NOME.get(k) or tt(k), n(m["alms_est"]), n(m["dsp"]), n(m["m10k"]), n(m["intervalo"]), n(m["fmax_ecp5"]), n(lat(m), 1 if lat(m) < 100 else 0)]))
tex("tab_circuitos.tex", "lrrrrrr", ["NPU", "ALMs est.", "DSP", "M10K", "ciclos", "MHz", "µs"], lin,
    "NPUs da \\texttt{tile\\_cnn}. \\texttt{p}: planos de bit; \\texttt{m}: peso inteiro; o número é a quantização da tabela seguinte e \\texttt{L} o número de faixas.\\label{t:circ}")
lin = [" & ".join([("atual (20 bits)" if k == "hoje" else tt(k))] + ["%s\\,/\\,%s" % (n(E[k][d][0], 3 if E[k][d][0] < 1 else 1), n(E[k][d][1], 2 if E[k][d][1] < 10 else 0)) for d in DOM])
       for k in ["hoje", "planos_8", "planos_10", "planos_15", "planos_15_perto", "mac_14", "mac_14_perto", "mac_18", "mac_18_perto"]]
tex("tab_erros.tex", "lrrrrr", ["quantização", "pulsos", "ruído", "fase", "empilha", "caixa"], lin, "Erro médio\\,/\\,máximo contra a rede de referência, em contagens de ADC.\\label{t:erros}")
lin = [" & ".join([str(L), n(217120 / L), n(C["p10_L%d" % L]["intervalo"]) if "p10_L%d" % L in C else "--", n(max(21120 / L, 915)),
                   n(C["m14_L%d" % L]["intervalo"]) if "m14_L%d" % L in C else "--"]) for L in (1, 2, 4, 8, 16, 32)]
tex("tab_velocidade.tex", "rrrrr", ["faixas", "planos: mínimo", "planos: medido", "inteiro: mínimo", "inteiro: medido"], lin,
    "Ciclos por janela contra o mínimo do teorema, itens (a) e (b). A diferença é a drenagem do pipeline, a escrita das saídas e as marcas.")
pior = []
for k in ("planos_8", "planos_10", "planos_15", "mac_14", "mac_18"):
    p = [d + (" (médio)" if E[k][d][0] > E["hoje"][d][0] else "") + (" (máximo)" if E[k][d][1] > E["hoje"][d][1] else "") for d in DOM
         if E[k][d][0] > E["hoje"][d][0] or E[k][d][1] > E["hoje"][d][1]]
    pior.append("%s: %s." % (tt(k), ", ".join(p).replace(") (", " e ") if p else "em nada"))
(DOC / "tab_piores.tex").write_text("Em relação à NPU atual, cada quantização calibrada perde nestes domínios. " + " ".join(pior) + "\n", encoding="utf-8")
lin = []
for r in ("jet_conv", "jet_mlp_b", "jet_norm_lote", "jet_linear"):
    for k in ["base_" + r] + [q for q in J if J[q]["rede"] == r and J[q]["tipo"] != "hoje"][::-1]:
        m = J[k]
        assert m["teste"] == "PASS"
        er = m.get("erro") or next(J[q]["hoje"] for q in J if J[q]["rede"] == r and "hoje" in J[q])
        lin.append(" & ".join([tt(r), {"hoje": "atual", "planos": "planos, L%d" % m["faixas"], "mac": "inteiro, L%d" % m["faixas"]}[m["tipo"]], n(m["alms_est"]), n(m["dsp"]), n(m["m10k"]),
                               n(m["intervalo"]), "%s\\,/\\,%s" % (n(er[0], 3), n(er[1], 2))]))
tex("tab_jatos.tex", "llrrrrr", ["rede", "NPU", "ALMs est.", "DSP", "M10K", "ciclos", "erro"], lin, "Redes de jatos. O erro (médio\\,/\\,máximo) é o da saída antes da softmax.")

M = json.load(open(RES / "modulos.json"))
F = [("controle", "controle, ponteiros e contadores"), ("vies_relu_sat", "viés, ReLU e saturação"), ("conta", "multiplicação e soma"),
     ("selecao_pesos", "seleção do bloco de pesos"), ("ativacoes", "entrada da memória de ativações"), ("resto", "registros de ligação e saída"), ("soma", "soma dos módulos")]
QUEM = ("base_tile_cnn_m1", "p10_L1", "p10_L1_estreita", "m18_L1")
lin = [" & ".join([t] + [n(M["modulos"][q][f]) for q in QUEM]) for f, t in F]
lin.insert(-1, "\\midrule")
tex("tab_modulos.tex", "lrrrr", ["parte", "atual", "p10\\_L1", "p10\\_L1\\_estreita", "m18\\_L1"], lin,
    "ALMs estimados de cada parte, com um multiplicador ou uma faixa. A soma passa do total da tabela~\\ref{t:circ} porque aqui a síntese não junta lógica de partes vizinhas.\\label{t:mod}")
V = [("planos_L1", "1. contadores e ponteiros binários"), ("planos_lfsr_L1", "2. ponteiros LFSR"), ("planos_w_L1", "3. um estado por janela, tabelas em equações"),
     ("planos_f_L1", "4. fins de laço gravados na memória")]
tex("tab_caminho.tex", "lrrr", ["versão do controle", "ALMs est.", "registradores", "ciclos"], [" & ".join([t] + [n(M["caminho"][v][k]) for k in ("alms_est", "regs", "intervalo")]) for v, t in V],
    "A NPU inteira de planos de bit, uma faixa e 9 M10K, a cada versão do controle. A quarta já tem ativações e acumulador 3 bits mais largos.\\label{t:cam}")
lin = [" & ".join([tt(q)] + ["%s\\,/\\,%s" % (n(E[k][d][0], 3), n(E[k][d][1], 2)) for d in ("pulsos", "empilha") for k in (q + "_perto", q)]) for q in ("planos_15", "mac_14", "mac_18")]
tex("tab_calibra.tex", "lrrrr", ["quantização", "pulsos, comum", "pulsos, calibrado", "empilha, comum", "empilha, calibrado"], lin,
    "O mesmo formato com arredondamento comum e com o calibrado: erro médio\\,/\\,máximo, em contagens de ADC.")

NA, VAR = (json.load(open(RES / f)) for f in ("na_atual.json", "na_atual_erros.json"))
assert all(m["teste"] == "PASS" for m in NA.values()), "há NPU atual modificada que não passou"
hoje = {k: dict(C["base_tile_cnn_" + k], erro=E["hoje"], usada=47, peso=20) for k in ("m1", "m16")}
LNA = [("atual", hoje["m1"]), ("com a \\ref{o:larg}", NA["larg_m1"]), ("com a \\ref{o:esc}", NA["esc_m1"]), ("com a \\ref{o:larg} e a \\ref{o:esc}", NA["larg_esc_m1"]),
       ("com a \\ref{o:estreita} (4096)", NA["estr_m1"]), None, ("atual, 16 mult.", hoje["m16"]), ("16 mult., \\ref{o:larg} e \\ref{o:esc}", NA["larg_esc_m16"])]
lin = ["\\midrule" if x is None else " & ".join([x[0], n(x[1]["peso"]), n(x[1]["usada"]), n(x[1]["alms_est"]), n(x[1]["dsp"]), n(x[1]["m10k"])]
       + ["%s\\,/\\,%s" % (n(x[1]["erro"][d][0], 3), n(x[1]["erro"][d][1], 2)) for d in ("pulsos", "empilha")]) for x in LNA]
um18 = [v["erro"]["pulsos"][0] for v in VAR.values() if v["peso"] == 18]
tex("tab_na_atual.tex", "lrrrrrrr", ["NPU", "peso", "soma", "ALMs est.", "DSP", "M10K", "erro, pulsos", "erro, empilha"], lin,
    "A NPU atual da \\texttt{tile\\_cnn} com as otimizações que são só do gerador. Peso e soma em bits; erro médio\\,/\\,máximo em contagens de ADC, com arredondamento comum.\\label{t:naatual}")
with open(DOC / "tab_na_atual.tex", "a", encoding="utf-8") as f:
    f.write("\\newcommand{\\varreMin}{%s}\\newcommand{\\varreMax}{%s}\\newcommand{\\varrePior}{%s}\n" % (
        n(min(um18), 3), n(max(um18), 3), n(max(v["erro"]["empilha"][1] for v in VAR.values()), 2)))

md = ["# Circuitos da tile_cnn", "", "ALMs: estimativa sobre a netlist do Yosys (alm.py). Fmax: ECP5, nextpnr, mediana de 3 sementes. Simulação bit a bit: todos PASS.", "",
      "| NPU | ALMs est. | LUTs | regs | DSP | M10K | ciclos | Fmax ECP5 | us |", "|---|---|---|---|---|---|---|---|---|"]
md += ["| %s | %d | %d | %d | %d | %d | %d | %.1f | %.1f |" % (k, m["alms_est"], m["luts"], m["regs"], m["dsp"], m["m10k"], m["intervalo"], m["fmax_ecp5"], lat(m)) for k, m in ((k, C[k]) for k in ORDEM if k)]
md += ["", "# Erro contra a rede de referência (médio / máximo, contagens de ADC, 20000 vetores por domínio; ruido: 20)", "", "| quantização | " + " | ".join(DOM) + " |", "|---" * 6 + "|"]
md += ["| %s | %s |" % (k, " | ".join("%.3f / %.2f" % tuple(E[k][d]) for d in DOM)) for k in E]
md += ["", "# As otimizações só do gerador, na NPU atual (na_atual.py; Verilog sem mudança)", "",
       "larg: largura provada (3); esc: escala por neurônio, 18 bits (5); estr: block_depth = 4096 (11).", "",
       "| NPU | bits do peso | bits da soma | ALMs est. | LUTs | regs | DSP | M10K | ciclos | Fmax ECP5 |", "|---" * 10 + "|"]
md += ["| %s | %d | %d | %d | %d | %d | %d | %d | %d | %s |" % (k, m["peso"], m["usada"], m["alms_est"], m["luts"], m["regs"], m["dsp"], m["m10k"], m["intervalo"], m.get("fmax_ecp5", "não medido"))
       for k, m in list(("atual_" + k, v) for k, v in hoje.items()) + sorted(NA.items())]
md += ["", "Erro da escala por neurônio com arredondamento comum, por largura do peso e deslocamento (o maior de cada largura é o maior em que os pesos cabem):", "",
       "| bits do peso | deslocamento | " + " | ".join(DOM) + " |", "|---" * 7 + "|"]
md += ["| %d | %d | %s |" % (v["peso"], v["desloca"], " | ".join("%.3f / %.2f" % tuple(v["erro"][d]) for d in DOM)) for v in sorted(VAR.values(), key=lambda v: (v["peso"], -v["desloca"]))]
(RES / "resultados.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("tabelas escritas")
