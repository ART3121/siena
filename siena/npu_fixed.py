"""An NPU with one network fixed in memory: no load port, the layers one after the other.

siena uses it for architecture = "npu" with loadable = false (target.macs,
target.skip_zeros). The NPU is the same as the loadable one (npu_compiler.py
sizes it, npu_writer.py writes its top), but its commands, weights and
biases are in memories initialized from files, and the load port is tied to
zero. The activations stay in the NPU's memory between layers. Dense and
conv1D layers.

macs is rounded down to a power of 2, and to what the network can use
(npu_compiler.macs_uteis): more MACs than the outputs of the largest layer do
not help, and in a conv1D the MACs must divide the filters. With skip_zeros
it skips the zero weights (only with one MAC and no conv1D).

gera_serie() writes:

  net.v                 module net_NAME: the NPU with its memories, inputs
                        one per cycle (x_valid / x_ready), outputs in groups of
                        M (y_valid), done at the end
  npu.v                 the NPU top, with only the blocks the network uses
  comandos.hex          the memories: one command per layer, the weights and
  pesos.hex, vies.hex   the biases in the order the NPU reads them
  net_tb.v              the testbench (templates/npu_fixed_tb.v.template)
  net_x.hex, net_y.hex  the test samples and the outputs the reference model
                        gives for them, with every layer saturated at XB bits

With `dentro`, a folder inside the project of another circuit (npu_sapho.py),
it writes only the NPU there, with no testbench and no project of its own.
"""
import json
import pathlib

from . import npu_compiler, npu_writer
from .reference import camada as passa_camada

from .paths import MODELOS, rel, pasta_saida, fecha_projeto


def teto(a, b):
    return -(-a // b)


def hexa(valores, bits):
    digitos = (bits + 3) // 4
    return "\n".join(format(v & ((1 << bits) - 1), "0%dx" % digitos) for v in valores) + "\n"


def latencia_serie(camadas, nm):
    """ciclos da série com nm MACs, da primeira entrada ao fim (sem pular pesos nulos)"""
    return npu_compiler.ativacoes_entrada(camadas[0]) + sum(
        npu_compiler.posicoes(c) * c["entradas"] * teto(c["saidas"], nm) + 4 for c in camadas)



def gera_serie(pasta, mult=1, jatos=None, esparsa=False, dentro=None, saida=None, bloco=0):
    """escreve o circuito em série e o testbench; devolve a pasta, os parâmetros e os ciclos previstos.
    Com `dentro`, uma pasta dentro do projeto de outro circuito, escreve só a rede (net.v, npu.v e as
    memórias) ali, sem testbench e sem projeto próprio. `bloco` é o MAX_DEPTH da memória de pesos
    (hardware/modules/mem/ram.v); 0 deixa a síntese escolher"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    nm = npu_compiler.macs_uteis(camadas, mult)
    npu, [(pesos, vies)] = npu_compiler.dimensiona([rede], nm, esparsa)
    npu["BLOCK_DEPTH"] = bloco
    nome = pasta.name
    if dentro:
        destino = pathlib.Path(dentro)
        destino.mkdir(parents=True, exist_ok=True)
    else:
        destino = pasta_saida(saida, "%s_serie_m%d%s" % (nome, nm, "_esparsa" if esparsa else ""))
    kb = npu["AMAX"].bit_length() - 1
    pw = npu["WB"] + kb + 1 if esparsa else npu["WB"]

    def palavras(faixas, bits, total):
        """as faixas juntas em palavras de nm faixas, completadas com zeros até o tamanho da memória"""
        m = (1 << bits) - 1
        p = [sum((faixas[i + f] & m) << (f * bits) for f in range(nm)) for i in range(0, len(faixas), nm)]
        return hexa(p + [0] * (total - len(p)), nm * bits)

    cmds = npu_compiler.comandos(camadas, npu)
    (destino / "comandos.hex").write_text(hexa(cmds + [0] * (npu["LMAX"] - len(cmds)), npu["bits_comando"]), encoding="utf-8")
    (destino / "pesos.hex").write_text(palavras(pesos, pw, npu["WMAX"]), encoding="utf-8")
    (destino / "vies.hex").write_text(palavras(vies, npu["AB"], npu["BMAX"]), encoding="utf-8")

    entradas = npu_compiler.ativacoes_entrada(camadas[0])
    previsto = entradas + len(pesos) + 5 * len(camadas) if esparsa else latencia_serie(camadas, nm)
    saidas = npu_compiler.posicoes(camadas[-1]) * camadas[-1]["saidas"]
    xb, ab = npu["XB"], npu["AB"]
    v = ["`timescale 1ns / 1ps",
         "// " + "=" * 72 + " //",
         "// Module Name: net_%s" % nome,
         "// Description: Written by siena/npu_fixed.py: do not edit.",
         "//              Network %s in series: the layers one after the other on the same" % nome,
         "//              hardware, with the network fixed in memory. %d MACs%s." % (nm, ", skipping zero weights" if esparsa else ""),
         "//              Latency: %d cycles from the first input to done." % previsto,
         "//              The inputs arrive one per cycle; the %d outputs leave in groups" % saidas,
         "//              of %d. The NPU is npu.v, next to this file." % nm,
         "// " + "=" * 72 + " //",
         "module net_%s (" % nome,
         "    input                  clk,",
         "    input                  rst,",
         "    input                  x_valid,",
         "    input  signed %-8s x_data," % ("[%d:0]" % (xb - 1)),
         "    output                 x_ready,",
         "    output                 y_valid,",
         "    output        %-8s y_data," % ("[%d:0]" % (nm * xb - 1)),
         "    output                 done",
         ");", "",
         "// Instances",
         "    npu u_npu ("]
    v += [
          "        .clk(clk),",
          "        .rst(rst),",
          "        .cfg_we(1'b0),",
          "        .cfg_sel(2'd0),",
          "        .cfg_addr(24'd0),",
          "        .cfg_data(%d'd0)," % ab,
          "        .x_valid(x_valid),",
          "        .x_data(x_data),",
          "        .x_ready(x_ready),",
          "        .y_valid(y_valid),",
          "        .y_data(y_data),",
          "        .done(done)",
          "    );", "", "endmodule", ""]
    (destino / "net.v").write_text("\n".join(v), encoding="utf-8")
    (destino / "npu.v").write_text(npu_writer.npu_v(npu, {"dir": rel(destino), "n_inputs": entradas}), encoding="utf-8")

    if dentro:
        return destino, npu, previsto
    usados = rede["jatos"][:jatos]
    xs, ys = [], []
    for jato in usados:
        a = jato
        for c in camadas:
            a = passa_camada(a, c, npu["AB"], npu["XB"])      # na série toda camada satura em XB
        xs += jato
        ys += a
    (destino / "net_x.hex").write_text(hexa(xs, npu["XB"]), encoding="utf-8")
    (destino / "net_y.hex").write_text(hexa(ys, npu["XB"]), encoding="utf-8")
    modelo_tb = (MODELOS / "npu_fixed_tb.v.template").read_text(encoding="utf-8")
    for chave, valor in (("@NAME@", nome), ("@NV@", len(usados)), ("@NI@", entradas),
                         ("@NO@", saidas), ("@XB@", npu["XB"]), ("@NM@", nm)):
        modelo_tb = modelo_tb.replace(chave, str(valor))
    (destino / "net_tb.v").write_text(modelo_tb, encoding="utf-8")
    fecha_projeto(destino, ["npu.v", "net.v"], "net_" + nome, "net_tb.v")
    return destino, npu, previsto
