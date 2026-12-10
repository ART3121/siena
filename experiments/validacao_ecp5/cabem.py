"""Quantas NPUs e quantos SAPHOs cabem num ECP5: a conta pelos recursos e a prova pelo roteamento.

Uso, da raiz do projeto, depois de mede_ecp5.py (que deixa results/ecp5.json):

    python3 experiments/validacao_ecp5/cabem.py [--sem-rotear]

A conta: para cada tamanho de ECP5 (25F, 45F, 85F; a capacidade é a que o nextpnr-ecp5 relata), o
número de cópias é o menor quociente entre o que o chip tem e o que uma cópia usa depois do roteamento
(results/ecp5.json), recurso a recurso: LUT4, FF, DP16KD, multiplicadores 18x18 e RAM distribuída. Os
pinos ficam de fora: num sistema com várias cópias elas não vão todas para fora do chip. O 12F não entra
porque o nextpnr o trata como o 25F, e os limites dele são os da folha de dados da Lattice.

A prova, só no 85F: um topo com o número de cópias da conta, ligadas em cadeia (a saída de uma é a
entrada da seguinte, para o Yosys não fundir cópias iguais), sintetizado e roteado pelo mesmo fluxo de
mede_ecp5.py, semente 1. Se o nextpnr rotear, as cópias cabem; a cópia seguinte já passa do número de
blocos de RAM do chip, então não precisa de rodada. Escreve results/cabem.json e results/cabem.md.
"""
import argparse
import json
import pathlib
import tempfile

import mede_ecp5 as m

AQUI = m.AQUI
CAPACIDADE = {   # o que o nextpnr-ecp5 relata como disponível (--pack-only, CABGA381)
    "LFE5U-25F": {"TRELLIS_COMB": 24288, "TRELLIS_FF": 24288, "DP16KD": 56, "MULT18X18D": 28, "TRELLIS_RAMW": 3036},
    "LFE5U-45F": {"TRELLIS_COMB": 43848, "TRELLIS_FF": 43848, "DP16KD": 108, "MULT18X18D": 72, "TRELLIS_RAMW": 5481},
    "LFE5U-85F": {"TRELLIS_COMB": 83640, "TRELLIS_FF": 83640, "DP16KD": 208, "MULT18X18D": 156, "TRELLIS_RAMW": 10455},
}
NOMES = {"TRELLIS_COMB": "LUT4", "TRELLIS_FF": "FF", "DP16KD": "DP16KD", "MULT18X18D": "multiplicadores",
         "TRELLIS_RAMW": "RAM distribuída"}

TOPO_NPU = """module varias (input clk, input rst, input x_valid, input signed [17:0] x_data,
               output y_valid, output [17:0] y_data, output done);
    wire [{n}:0] v;
    wire [18*({n}+1)-1:0] d;
    wire [{n}-1:0] fim;
    assign v[0] = x_valid;
    assign d[17:0] = x_data;
    genvar i;
    generate for (i = 0; i < {n}; i = i + 1) begin : g
        {topo} u (.clk(clk), .rst(rst), .x_valid(v[i]), .x_data(d[18*i +: 18]), .x_ready(),
                 .y_valid(v[i+1]), .y_data(d[18*(i+1) +: 18]), .done(fim[i]));
    end endgenerate
    assign y_valid = v[{n}];
    assign y_data = d[18*{n} +: 18];
    assign done = |fim;
endmodule
"""

TOPO_SAPHO = """module varias (input clk, input rst, input signed [31:0] in, output signed [31:0] out,
               output req_in, output out_en);
    wire [32*({n}+1)-1:0] d;
    wire [{n}-1:0] req, en;
    assign d[31:0] = in;
    genvar i;
    generate for (i = 0; i < {n}; i = i + 1) begin : g
        cnn_sapho u (.clk(clk), .rst(rst), .in(d[32*i +: 32]), .out(d[32*(i+1) +: 32]),
                     .req_in(req[i]), .out_en(en[i]));
    end endgenerate
    assign out = d[32*{n} +: 32];
    assign req_in = |req;
    assign out_en = |en;
endmodule
"""


def uso_por_copia(c):
    u = dict(c["rodadas"][0]["uso"])
    u["TRELLIS_RAMW"] = u.get("TRELLIS_RAMW", 0)
    return u


def conta(uso, cap):
    """o número de cópias e o recurso que limita"""
    q = {k: cap[k] // uso[k] for k in cap if uso.get(k)}
    limite = min(q, key=q.get)
    return q[limite], NOMES[limite]


def prova(rotulo, pasta, n):
    tipo = "sapho" if rotulo.startswith("SAPHO") else "npu"
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        if tipo == "npu":
            arquivos, topo, _ = m.fontes_npu(pasta)
            texto = TOPO_NPU.format(n=n, topo=topo)
        else:
            arquivos, topo, _ = m.fontes_sapho(pasta, tmp)
            texto = TOPO_SAPHO.format(n=n)
        (tmp / "varias.v").write_text(texto, encoding="utf-8")
        rede, _ = m.sintetiza(arquivos + [tmp / "varias.v"], "varias", pasta, tmp, defer=(tipo == "sapho"))
        uso, fmax, _ = m.posiciona(rede, 1, tmp)
    return uso, fmax


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-rotear", action="store_true")
    a = ap.parse_args()
    medida = json.load(open(AQUI / "results" / "ecp5.json", encoding="utf-8"))
    pastas = {rotulo: pasta for rotulo, _, pasta in m.CIRCUITOS}
    saida = {"conta": [], "prova": []}
    for c in medida["circuitos"]:
        uso = uso_por_copia(c)
        linha = {"circuito": c["circuito"]}
        for chip, cap in CAPACIDADE.items():
            linha[chip] = conta(uso, cap)
        saida["conta"].append(linha)
        if not a.sem_rotear:
            n = linha["LFE5U-85F"][0]
            usado, fmax = prova(c["circuito"], pastas[c["circuito"]], n)
            saida["prova"].append({"circuito": c["circuito"], "copias": n, "uso": usado, "fmax": fmax})
            print("%-40s %d cópias roteadas, %.1f MHz, %s" % (c["circuito"], n, fmax, usado), flush=True)
    json.dump(saida, open(AQUI / "results" / "cabem.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    escreve(saida)


def escreve(s):
    chips = list(CAPACIDADE)
    t = ["Saída de `cabem.py`. Cópias que cabem pela conta dos recursos de uma cópia roteada "
         "(results/ecp5.json) contra a capacidade que o nextpnr-ecp5 relata; entre parênteses, o recurso que "
         "acaba primeiro.", "",
         "| circuito | " + " | ".join(chips) + " |", "|---|" + "---|" * len(chips)]
    for linha in s["conta"]:
        t.append("| %s | %s |" % (linha["circuito"], " | ".join("%d (%s)" % tuple(linha[c]) for c in chips)))
    if s["prova"]:
        cap = CAPACIDADE["LFE5U-85F"]
        t += ["", "Prova no LFE5U-85F: as cópias da conta, ligadas em cadeia num topo só, roteadas pelo "
              "nextpnr-ecp5 (semente 1, relógio pedido de %d MHz)." % m.ALVO_MHZ, "",
              "| circuito | cópias | LUT4 | FF | DP16KD | multiplicadores | Fmax (MHz) |", "|---|---|---|---|---|---|---|"]
        for p in s["prova"]:
            u = p["uso"]
            t.append("| %s | %d | %d de %d | %d de %d | %d de %d | %d de %d | %.1f |" % (
                p["circuito"], p["copias"], u.get("TRELLIS_COMB", 0), cap["TRELLIS_COMB"],
                u.get("TRELLIS_FF", 0), cap["TRELLIS_FF"], u.get("DP16KD", 0), cap["DP16KD"],
                u.get("MULT18X18D", 0), cap["MULT18X18D"], p["fmax"]))
    (AQUI / "results" / "cabem.md").write_text("\n".join(t) + "\n", encoding="utf-8")
    print("\n".join(t))


if __name__ == "__main__":
    main()
