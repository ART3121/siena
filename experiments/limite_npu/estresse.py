"""Teste duro do protocolo, por cima do banco de testes comum: buracos ao acaso em x_valid, entrada oferecida
antes de x_ready, janelas coladas e reset de um ciclo em instantes ao acaso (na carga, no meio da conta, na
escrita), sempre seguido de uma janela inteira conferida.

    .venv/bin/python experiments/limite_npu/estresse.py PASTA...
"""
import concurrent.futures as cf
import pathlib
import re
import subprocess
import sys
import tempfile

import mede
from siena import tools

TB = """`timescale 1ns / 1ps
module duro_tb;
    localparam NV = %(NV)d, NI = %(NI)d, NO = %(NO)d, XI = %(XI)d, YB = %(YB)d, VOLTAS = %(VOLTAS)d, LAT = %(LAT)d;
    reg clk = 0, rst = 1, x_valid = 0;
    reg signed [XI-1:0] x_data = 0;
    wire x_ready, y_valid, done;
    wire [YB-1:0] y_data;
    %(top)s u (.clk(clk), .rst(rst), .x_valid(x_valid), .x_data(x_data), .x_ready(x_ready), .y_valid(y_valid), .y_data(y_data), .done(done));
    reg [XI-1:0] vx [0:NV*NI-1];
    reg [YB-1:0] vy [0:NV*NO-1];
    always #5 clk = ~clk;

    integer s = %(semente)d, errors = 0, checked = 0, v, n, k, j, cut, t, resets = 0;
    reg fire;

    // one window; cut >= 0: a reset of one cycle after that many cycles, and the window is dropped
    task janela(input integer n, input integer cut);
        begin
            k = 0; j = 0; t = 0;
            while (j < NO && !(cut >= 0 && t >= cut)) begin
                x_valid = (k < NI) && ($random(s) %% 3 != 0);
                x_data  = x_valid ? vx[n*NI + k] : $random(s);
                #1 fire = x_valid & x_ready;
                if (y_valid) begin
                    if (cut < 0) begin
                        checked = checked + 1;
                        if (y_data !== vy[n*NO + j]) begin
                            errors = errors + 1;
                            if (errors < 6) $display("ERRO janela %%0d saida %%0d: %%h, esperado %%h", n, j, y_data, vy[n*NO + j]);
                        end
                    end
                    j = j + 1;
                end
                @(negedge clk);
                if (fire) k = k + 1;
                t = t + 1;
                if (t > 4*LAT + 1000) begin $display("ERRO: parou"); $fatal(1); end
            end
            x_valid = 0;
            if (cut >= 0) begin
                x_valid = $random(s);
                rst = 1; @(negedge clk); rst = 0; resets = resets + 1;
            end
        end
    endtask

    initial begin
        $readmemh("net_x.hex", vx);
        $readmemh("net_y.hex", vy);
        repeat (3) @(negedge clk);
        rst = 0;
        for (v = 0; v < VOLTAS; v = v + 1) begin
            n = $unsigned($random(s)) %% NV;
            case (v %% 4)
                0: janela(n, $unsigned($random(s)) %% (3*NI));       // reset in the load
                1: janela(n, $unsigned($random(s)) %% LAT);          // anywhere
                default: ;
            endcase
            janela($unsigned($random(s)) %% NV, -1);
        end
        if (errors == 0) $display("duro_tb: PASSED, %%0d saidas, %%0d resets", checked, resets);
        else begin $display("duro_tb: FAILED, %%0d erros em %%0d", errors, checked); $fatal(1); end
        $finish;
    end
endmodule
"""


def roda(pasta, voltas=24):
    pasta = pathlib.Path(pasta).resolve()
    p = mede.projeto(pasta)
    tb = (pasta / "net_tb.v").read_text(encoding="utf-8")
    c = {k: int(re.search(r"\b%s = (\d+)" % k, tb)[1]) for k in ("NV", "NI", "NO", "XI", "XB")}
    lat = mede.CICLOS.get(pasta.name) or 3000
    v = tools.find("verilator")
    with tempfile.TemporaryDirectory() as t:
        pathlib.Path(t, "duro_tb.v").write_text(TB % {"NV": c["NV"], "NI": c["NI"], "NO": c["NO"], "XI": c["XI"], "YB": c["XB"], "VOLTAS": voltas, "LAT": lat,
                                                       "top": p["top"], "semente": 11}, encoding="utf-8")
        r = subprocess.run([v, "--binary", "--main", "-j", "1", "-Wno-fatal", "-Wno-TIMESCALEMOD", "--timing", "--x-assign", "unique", "--x-initial", "unique",
                            "-O3", "-CFLAGS", "-O1", "--top-module", "duro_tb", "-Mdir", t] + p["sources"] + [t + "/duro_tb.v"],
                           cwd=pasta, capture_output=True, text=True, env=tools.environment(v))
        if r.returncode:
            return pasta.name, "não compilou: " + (r.stdout + r.stderr)[-400:]
        r = subprocess.run([t + "/Vduro_tb", "+verilator+rand+reset+2", "+verilator+seed+9"], cwd=pasta, capture_output=True, text=True, timeout=600)
    return pasta.name, "\n".join(l for l in r.stdout.splitlines() if "duro_tb" in l or "ERRO" in l)[-500:]


if __name__ == "__main__":
    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(roda, sys.argv[1:]))
    for n, s in res:
        print("%-20s %s" % (n, s))
    sys.exit(any("PASSED" not in s for _, s in res))
