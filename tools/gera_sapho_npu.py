"""O SAPHO com a NPU ao lado: o processador entrega a janela pelo link e pega as saídas.

Uso, da raiz do projeto:

    python3 tools/gera_sapho_npu.py PASTA [--mult M] [--sem-laco] [--bits B] [--jatos N]

PASTA tem um rede_fixa.json (de quantiza_rede.py), com camadas densas ou
conv1D. A rede vira o circuito dedicado em série de gera_dedicado.py, com M
MACs, e fica no link 0 de um processador SAPHO, atrás de
rtl/adapters/link_sapho.v. O programa do processador não faz conta da rede:
lê as entradas na porta 0, entrega cada uma com toma_sync, pega as saídas
com cade_sync e escreve na porta 0. O YANC e o processador são os do bundle
da AURORA, sem mudança.

O programa tem duas formas. Na padrão, um laço para as entradas e outro para
as saídas: o programa não cresce com a rede, e cada palavra custa as
instruções de uma volta do laço. Com --sem-laco, uma linha de toma_sync por
entrada e uma de cade_sync por saída: duas instruções por palavra, menos
ciclos, e o programa cresce com o número de entradas e de saídas.

O processador se chama NOME_link (NOME é o da pasta da rede), ou
NOME_link_semlaco, com _bB no fim se --bits pedir uma palavra diferente da
menor possível, e fica na raiz do projeto, onde a AURORA põe os
processadores:

  NOME_link/NOME_link.cmm      o programa
  NOME_link/input_0.txt        as entradas dos vetores de teste e
  NOME_link/cade_0.txt         as saídas certas, para o testbench do próprio
                               YANC fazer o papel da NPU (aurora sim -p)
  build/NOME_serie_mM/        a rede, de gera_dedicado.py; se já existe, é
                               usada como está
  build/sapho_NOME_link_mM/   system.v, o processador, o adaptador e a rede
                               ligados, com as portas de um processador (in,
                               out, req_in, out_en); sapho_npu_tb.v, x.hex e
                               y.hex, o testbench que confere as saídas e
                               conta os ciclos

e confere com:  aurora sim build/sapho_NOME_link_mM/sapho_npu_tb.v

A palavra cruza o link como está: o processador entrega as ativações em
inteiro de ponto fixo, na escala da entrada da rede, e recebe as saídas na
escala da saída. O adaptador fica com os XB bits de baixo da palavra que
chega e estende o sinal da que volta. A menor palavra do processador é
portanto XB, os bits de uma ativação da NPU, e é a que o gerador usa sem
--bits: a soma dos produtos, que no programa em C± pedia 27 bits no jet
tagger, agora é feita do outro lado do link.

As saídas certas são as do modelo de referência com todas as ativações em
XB bits, que é a conta da NPU em série (rtl/core/npu.v). Depois dos vetores de
teste vão dois de canto, com todas as entradas no maior e no menor valor da
faixa: no do menor, toda palavra entregue à NPU tem o bit de sinal.
"""
import argparse
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compila_npu  # noqa: E402
import gera_dedicado  # noqa: E402
from densa import camada as passa_camada  # noqa: E402

from caminhos import RAIZ, PROJETO, RTL, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, NUCLEO_NPU, NUCLEO_DENSA, ADAPTADOR_LINK, rel, mostra  # noqa: E402,F401


def fonte(rede, ne, ns, bits, sem_laco):
    """o programa em C±"""
    entrega, devolve = "toma_sync(0, in(0));", "out(0, cade_sync(0));"
    if sem_laco:
        corpo = ["        " + entrega] * ne + ["        " + devolve] * ns
    else:
        corpo = ["        for (j = 0; j < %d; j++) %s" % (ne, entrega),
                 "        " + devolve if ns == 1 else "        for (j = 0; j < %d; j++) %s" % (ns, devolve)]
    return "\n".join([
        "// Escrito por tools/gera_sapho_npu.py: não editar.",
        "// A rede %s roda na NPU que está no link 0 (rtl/adapters/link_sapho.v)." % rede,
        "// Lê as %d entradas de uma janela na porta 0, entrega à NPU, pega as %d" % (ne, ns),
        "// saídas e escreve na porta 0.",
        "#NUBITS %d" % bits, "#NUIOIN 1", "#NUIOOU 1", "",
        "void main()", "{"] + ([] if sem_laco else ["    int j;"]) + ["    while (1)", "    {"]
        + corpo + ["    }", "}", ""])


def conjunto(nome, proc, rede, pasta_rede, npu, ns, bits):
    """o Verilog que liga o processador, o adaptador e a rede"""
    xb, nm = npu["XB"], npu["NM"]
    return "\n".join([
        "`timescale 1ns / 1ps",
        "// " + "=" * 72 + " //",
        "// Module Name: %s" % nome,
        "// Description: Written by tools/gera_sapho_npu.py: do not edit.",
        "//              The SAPHO processor %s with the NPU of network %s (%d MAC%s)"
        % (proc, rede, nm, "" if nm == 1 else "s"),
        "//              on link 0. Outside, the ports of a processor: in, out, req_in",
        "//              and out_en.",
        "// " + "=" * 72 + " //",
        '`include "%s/net.v"' % pasta_rede, "",
        "module %s (" % nome,
        "    input                  clk,",
        "    input                  rst,",
        "    input  signed %-8s in," % ("[%d:0]" % (bits - 1)),
        "    output signed %-8s out," % ("[%d:0]" % (bits - 1)),
        "    output                 req_in,",
        "    output                 out_en",
        ");", "",
        "// Auxiliar Wires",
        "    wire toma;",
        "    wire valeu;",
        "    wire cade;",
        "    wire taqui;",
        "    wire [%d:0] toma_dado;" % (bits - 1),
        "    wire [%d:0] cade_dado;" % (bits - 1),
        "    wire x_valid;",
        "    wire x_ready;",
        "    wire y_valid;",
        "    wire done;",
        "    wire [%d:0] x_data;" % (xb - 1),
        "    wire [%d:0] y_data;" % (nm * xb - 1), "",
        "// Instances",
        "    %s u_sapho (" % proc,
        "        .clk(clk),",
        "        .rst(rst),",
        "        .in(in),",
        "        .out(out),",
        "        .req_in(req_in),",
        "        .out_en(out_en),",
        "        .toma_0(toma),",
        "        .valeu_0(valeu),",
        "        .toma_dado(toma_dado),",
        "        .cade_0(cade),",
        "        .taqui_0(taqui),",
        "        .cade_dado_0(cade_dado)",
        "    );", "",
        "    link_sapho #(",
        "        .NB(%d)," % bits,
        "        .XB(%d)," % xb,
        "        .NM(%d)," % nm,
        "        .NO(%d)" % ns,
        "    ) u_link (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .toma(toma),",
        "        .valeu(valeu),",
        "        .toma_dado(toma_dado),",
        "        .cade(cade),",
        "        .taqui(taqui),",
        "        .cade_dado(cade_dado),",
        "        .x_valid(x_valid),",
        "        .x_data(x_data),",
        "        .x_ready(x_ready),",
        "        .y_valid(y_valid),",
        "        .y_data(y_data)",
        "    );", "",
        "    net_%s u_net (" % rede,
        "        .clk(clk),",
        "        .rst(rst),",
        "        .x_valid(x_valid),",
        "        .x_data(x_data),",
        "        .x_ready(x_ready),",
        "        .y_valid(y_valid),",
        "        .y_data(y_data),",
        "        .done(done)",
        "    );", "", "endmodule", ""])


def hexa(valores, bits):
    return "".join("%0*x\n" % ((bits + 3) // 4, v & ((1 << bits) - 1)) for v in valores)


def gera(pasta, mult=1, bits=None, jatos=None, sem_laco=False):
    """escreve a rede, o processador, o conjunto e o testbench; devolve o que foi escrito"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    nm = gera_dedicado.macs_serie(camadas, mult)
    pasta_rede = GERADO / ("%s_serie_m%d" % (pasta.name, nm))
    if (pasta_rede / "net.v").exists():        # a rede já gerada fica como está, com o testbench dela
        npu = compila_npu.dimensiona([rede], nm)[0]
        previsto = gera_dedicado.latencia_serie(camadas, nm)
    else:
        pasta_rede, npu, previsto = gera_dedicado.gera_serie(pasta, mult, jatos)
    xb = npu["XB"]
    ne = compila_npu.ativacoes_entrada(camadas[0])
    ns = compila_npu.posicoes(camadas[-1]) * camadas[-1]["saidas"]
    if bits is None:
        bits = xb
    if not xb <= bits <= 32:
        sys.exit("gera_sapho_npu.py: a palavra do processador vai de %d (os bits de uma ativação de %s) a 32"
                 % (xb, pasta.name))
    if not sem_laco and max(ne, ns) >= 1 << (bits - 1):
        sys.exit("gera_sapho_npu.py: o contador do programa não cabe em %d bits" % bits)

    proc = "%s_link%s%s" % (pasta.name, "_semlaco" if sem_laco else "", "" if bits == xb else "_b%d" % bits)
    pproc = PROJETO / proc
    if not (pproc / (proc + ".cmm")).exists():
        r = subprocess.run(["aurora", "proc", "add", proc], cwd=PROJETO, capture_output=True, text=True)
        if r.returncode:
            sys.exit("gera_sapho_npu.py: a AURORA não criou o processador %s\n%s" % (proc, r.stdout + r.stderr))
    (pproc / (proc + ".cmm")).write_text(fonte(pasta.name, ne, ns, bits, sem_laco), encoding="utf-8")

    c0 = camadas[0]
    hi = (1 << (c0["bits_entrada"] - 1)) - 1
    vetores = rede["jatos"][:jatos] if jatos else rede["jatos"]
    extremos = [[hi] * ne, [-hi - 1] * ne]
    x, y = [], []
    for v in vetores + extremos:
        a = v
        for c in camadas:
            a = passa_camada(a, c, npu["AB"], xb)          # a conta da NPU em série: tudo em XB bits
        x += v
        y += a
    (pproc / "input_0.txt").write_text("".join("%d\n" % v for v in x), encoding="utf-8")
    (pproc / "cade_0.txt").write_text("".join("%d\n" % v for v in y), encoding="utf-8")

    nome = "sapho_%s_m%d" % (proc, nm)
    destino = GERADO / nome
    destino.mkdir(parents=True, exist_ok=True)
    onde = rel(destino)
    (destino / "system.v").write_text(
        conjunto(nome, proc, pasta.name, rel(pasta_rede), npu, ns, bits), encoding="utf-8")
    (destino / "x.hex").write_text(hexa(x, bits), encoding="utf-8")
    (destino / "y.hex").write_text(hexa(y, bits), encoding="utf-8")
    nv = len(vetores) + len(extremos)
    troca = {"NAME": nome, "PROC": proc, "NET": pasta.name, "DIR": onde,
             "NV": nv, "NT": len(vetores), "NI": ne, "NO": ns, "NB": bits,
             # folga larga: o link gasta por volta de 10 ciclos por palavra
             "LIMIT": nv * (previsto + 100 * (ne + ns) + 1000)}
    tb = (MODELOS / "sapho_npu_tb.v.template").read_text(encoding="utf-8")
    for k, v in troca.items():
        tb = tb.replace("@%s@" % k, str(v))
    (destino / "sapho_npu_tb.v").write_text(tb, encoding="utf-8")
    return {"nome": nome, "proc": proc, "destino": destino, "bits": bits, "npu": npu, "previsto": previsto,
            "entradas": ne, "saidas": ns, "vetores": len(vetores), "cantos": len(extremos)}


def main():
    args = argparse.ArgumentParser(description="um processador SAPHO com a NPU de uma rede no link")
    args.add_argument("pasta", nargs="?", default=str(REDES / "jet_tagger"))
    args.add_argument("--mult", type=int, default=1, help="MACs da NPU (padrão: 1)")
    args.add_argument("--sem-laco", action="store_true", help="o programa sem laço: uma linha por palavra")
    args.add_argument("--bits", type=int, help="a palavra do processador (#NUBITS); sem isto, a de uma ativação da NPU")
    args.add_argument("--jatos", type=int, help="vetores de teste (sem isto, todos)")
    a = args.parse_args()
    g = gera(a.pasta, a.mult, a.bits, a.jatos, a.sem_laco)
    print("processador %s, palavra de %d bits; NPU com %d MAC%s, %d ciclos previstos por inferência"
          % (g["proc"], g["bits"], g["npu"]["NM"], "" if g["npu"]["NM"] == 1 else "s", g["previsto"]))
    print("%d vetores de teste e %d de canto" % (g["vetores"], g["cantos"]))
    print("confere com, em hardware/:  aurora sim %s/sapho_npu_tb.v" % rel(g["destino"]))


if __name__ == "__main__":
    main()
