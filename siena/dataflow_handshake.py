"""Dataflow with a handshake input: one block of hardware per layer, sized by a number of multipliers.

siena uses it for architecture = "dataflow" with input = "handshake"
(target.multipliers). Each layer is one
hardware/modules/dataflow/handshake/dense.v, with its own multipliers and
its weights in its own memories, and the layers are chained by data, valid
and ready: a layer takes the next sample when the one after it is ready, so
the input waits when the accelerator is busy. The activations stay in
registers between layers. Dense layers only (a network with conv1D goes to
the NPU or to the stream input).

The planner splits the M multipliers among the layers for the lowest
latency. A layer has NM MACs (outputs in parallel) of NP products per cycle
(inputs in parallel): NM * NP multipliers and
ceil(inputs / NP) * ceil(outputs / NM) cycles, plus 3. For each layer only
the shapes where more multipliers give fewer cycles matter; at each step the
planner advances the layer where each extra multiplier saves the most
cycles, while it fits in M. The least is one multiplier per layer; the M
that uses everything is the number of products of the network, each layer in
one cycle. The accelerator takes a new sample every so many cycles as its
slowest layer needs.

gera() writes, into the output folder (with siena.json, and a copy in
modules/ of the modules of hardware/modules/ it uses):

  net.v                 module net_NAME, one dense per layer
  camadaL_pesos.hex     the memories of layer L, in the format of
  camadaL_vies.hex      hardware/modules/dataflow/handshake/dense.v
  net_tb.v              the testbench: the first N test samples of the
  net_x.hex, net_y.hex  network (all, when N is not given) and the outputs
                        the reference model gives for them

The .hex paths inside net.v are relative to the output folder, where
simulation and synthesis run.
"""
import json
import pathlib

from .reference import camada as passa_camada
from . import curves

from .paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, pasta_saida, fecha_projeto, SienaError, arquivos_do_projeto  # noqa: E402,F401


def teto(a, b):
    return -(-a // b)


def ciclos(c, forma):
    """ciclos de uma camada com forma = (MACs, produtos por ciclo), da entrada aceita à saída válida"""
    nm, npc = forma
    return teto(c["entradas"], npc) * teto(c["saidas"], nm) + 3


def opcoes(c):
    """as formas que valem a pena para uma camada: (multiplicadores, ciclos, (nm, npc)), com os
    multiplicadores crescendo e os ciclos diminuindo"""
    # só os nm e npc que são o menor valor para o seu número de grupos ou de ciclos
    nms = sorted({teto(c["saidas"], g) for g in range(1, c["saidas"] + 1)})
    nps = sorted({teto(c["entradas"], k) for k in range(1, c["entradas"] + 1)})
    # com o mesmo custo e os mesmos ciclos, fica a de menos produtos por ciclo (menos soma em série)
    todas = sorted((nm * npc, ciclos(c, (nm, npc)), npc, nm) for nm in nms for npc in nps)
    fronteira = []
    for mult, cic, npc, nm in todas:
        if not fronteira or cic < fronteira[-1][1]:
            fronteira.append((mult, cic, (nm, npc)))
    return fronteira


def planeja(camadas, mult):
    """a forma (MACs, produtos por ciclo) de cada camada, com `mult` multiplicadores no total"""
    if mult < len(camadas):
        raise SienaError("the handshake dataflow needs at least one multiplier per layer: %d" % len(camadas))
    fronteiras = [opcoes(c) for c in camadas]
    onde = [0] * len(camadas)
    while True:
        sobra = mult - sum(f[i][0] for f, i in zip(fronteiras, onde))
        melhor = None
        for l, (f, i) in enumerate(zip(fronteiras, onde)):
            for j in range(i + 1, len(f)):
                custo = f[j][0] - f[i][0]
                if custo > sobra:
                    break
                ganho = (f[i][1] - f[j][1]) / custo
                if melhor is None or ganho > melhor[0]:
                    melhor = (ganho, l, j)
        if melhor is None:
            return [f[i][2] for f, i in zip(fronteiras, onde)]
        onde[melhor[1]] = melhor[2]


def descreve(plano):
    """o plano em texto: MACs x produtos por ciclo de cada camada"""
    return " + ".join("%d" % nm if npc == 1 else "%dx%d" % (nm, npc) for nm, npc in plano)


def hexa(valores, bits):
    digitos = (bits + 3) // 4
    return "\n".join(format(v & ((1 << bits) - 1), "0%dx" % digitos) for v in valores) + "\n"


def memorias(c, nm, npc=1):
    """as palavras da memória de pesos e de vieses de uma camada com nm MACs de npc produtos por ciclo"""
    ng, nc, wb = teto(c["saidas"], nm), teto(c["entradas"], npc), c["bits_peso"]
    mascara = (1 << wb) - 1
    palavras = []
    for g in range(ng):
        for k in range(nc):
            palavra = 0
            for m in range(nm):
                for p in range(npc):
                    j, e = g * nm + m, k * npc + p
                    if j < c["saidas"] and e < c["entradas"]:
                        palavra |= (c["pesos"][j][e] & mascara) << ((m * npc + p) * wb)
            palavras.append(palavra)
    ab = c["bits_acc"]
    vies = c["vies"] + [0] * (ng * nm - c["saidas"])
    grupos_vies = [sum((vies[g * nm + m] & ((1 << ab) - 1)) << (m * ab) for m in range(nm)) for g in range(ng)]
    return hexa(palavras, nm * npc * wb), hexa(grupos_vies, nm * ab)


def alem_da_relu(c):
    """os parâmetros LEAK, CLIP, LO e HI da camada, só os que ela usa (leaky ReLU, relu6, hard tanh...), e os
    da curva (sigmoide, tanh)"""
    linhas = ["        .LEAK(%d)," % c["vaza"]] if c.get("vaza") else []
    if c.get("corta"):
        linhas += ["        .CLIP(1),", "        .LO(%d)," % c["corta"][0], "        .HI(%d)," % c["corta"][1]]
    return linhas + curves.instance_lines(c)


def gera(pasta, mult=None, jatos=None, saida=None):
    """escreve o circuito e o testbench; devolve a pasta escrita e o plano"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    if any(c.get("posicoes", 1) > 1 for c in camadas):
        raise SienaError("%s has conv1D layers: the handshake dataflow takes dense layers only; use architecture = \"npu\", or input = \"stream\""
                         % pasta.name)
    for a, b in zip(camadas, camadas[1:]):
        assert a["saidas"] == b["entradas"] and a["bits_saida"] == b["bits_entrada"]
    mult = mult or len(camadas)
    plano = planeja(camadas, mult)
    nome = pasta.name
    destino = pasta_saida(saida, "%s_m%d" % (nome, mult))

    # o circuito
    entradas_v = camadas[0]["entradas"] * camadas[0]["bits_entrada"]
    saidas_v = camadas[-1]["saidas"] * camadas[-1]["bits_saida"]
    v = ["`timescale 1ns / 1ps",
         "// " + "=" * 72 + " //",
         "// Module Name: net_%s" % nome,
         "// Description: Written by siena/dataflow_handshake.py: do not edit.",
         "//              Network %s, %s." % (nome, " -> ".join([str(camadas[0]["entradas"])] + [str(c["saidas"]) for c in camadas])),
         "//              Knob: %d multipliers asked, %d used, %s per layer."
         % (mult, sum(nm * npc for nm, npc in plano), descreve(plano)),
         "//              Latency: %d cycles from the accepted input to the valid output."
         % (sum(ciclos(c, f) for c, f in zip(camadas, plano))),
         "// " + "=" * 72 + " //",
         "module net_%s (" % nome,
         "    input                  clk,",
         "    input                  rst,",
         "    input  %-15s x,           // %d inputs of %d bits"
         % ("[%d:0]" % (entradas_v - 1), camadas[0]["entradas"], camadas[0]["bits_entrada"]),
         "    input                  in_valid,",
         "    output                 in_ready,",
         "    output %-15s y,           // %d outputs of %d bits"
         % ("[%d:0]" % (saidas_v - 1), camadas[-1]["saidas"], camadas[-1]["bits_saida"]),
         "    output                 out_valid,",
         "    input                  out_ready",
         ");", "",
         "// Auxiliar Wires"]
    for l, c in enumerate(camadas[:-1], 1):
        v.append("    wire [%d:0] a%d;" % (c["saidas"] * c["bits_saida"] - 1, l))
        v.append("    wire v%d;" % l)
        v.append("    wire r%d;" % l)
    v += ["", "// Instances"]
    for l, (c, (nm, npc)) in enumerate(zip(camadas, plano), 1):
        pesos, vies = memorias(c, nm, npc)
        (destino / ("camada%d_pesos.hex" % l)).write_text(pesos, encoding="utf-8")
        (destino / ("camada%d_vies.hex" % l)).write_text(vies, encoding="utf-8")
        ultima = l == len(camadas)
        xe, ve, re_ = ("x", "in_valid", "in_ready") if l == 1 else ("a%d" % (l - 1), "v%d" % (l - 1), "r%d" % (l - 1))
        ys, vs, rs = ("y", "out_valid", "out_ready") if ultima else ("a%d" % l, "v%d" % l, "r%d" % l)
        v += ["    // %s: %d -> %d, %d MACs of %d products per cycle, %d cycles"
              % (c["nome"], c["entradas"], c["saidas"], nm, npc, ciclos(c, (nm, npc))),
              "    dense #(",
              "        .NI(%d)," % c["entradas"],
              "        .NO(%d)," % c["saidas"],
              "        .NM(%d)," % nm,
              "        .NP(%d)," % npc,
              "        .XB(%d)," % c["bits_entrada"],
              "        .WB(%d)," % c["bits_peso"],
              "        .AB(%d)," % c["bits_acc"],
              "        .YB(%d)," % c["bits_saida"],
              "        .SHIFT(%d)," % c["desloca"],
              "        .RELU(%d)," % int(c["relu"])] + alem_da_relu(c) + [
              '        .WEIGHTS_FILE("%s"),' % rel(destino / ("camada%d_pesos.hex" % l)),
              '        .BIAS_FILE("%s")' % rel(destino / ("camada%d_vies.hex" % l)),
              "    ) u_layer%d (" % l,
              "        .clk(clk),",
              "        .rst(rst),",
              "        .x(%s)," % xe,
              "        .in_valid(%s)," % ve,
              "        .in_ready(%s)," % re_,
              "        .y(%s)," % ys,
              "        .out_valid(%s)," % vs,
              "        .out_ready(%s)" % rs,
              "    );", ""]
    v += ["endmodule", ""]
    (destino / "net.v").write_text("\n".join(v), encoding="utf-8")

    # os vetores e o testbench
    usados = rede["jatos"][:jatos]
    xs, ys = [], []
    for jato in usados:
        a = jato
        for c in camadas:
            a = passa_camada(a, c)
        xs += jato
        ys += a
    (destino / "net_x.hex").write_text(hexa(xs, camadas[0]["bits_entrada"]), encoding="utf-8")
    (destino / "net_y.hex").write_text(hexa(ys, camadas[-1]["bits_saida"]), encoding="utf-8")
    modelo_tb = (MODELOS / "net_tb.v.template").read_text(encoding="utf-8")
    for chave, valor in (("@NAME@", nome), ("@NV@", len(usados)),
                         ("@NI@", camadas[0]["entradas"]), ("@XB@", camadas[0]["bits_entrada"]),
                         ("@NO@", camadas[-1]["saidas"]), ("@YB@", camadas[-1]["bits_saida"])):
        modelo_tb = modelo_tb.replace(chave, str(valor))
    (destino / "net_tb.v").write_text(modelo_tb, encoding="utf-8")
    fecha_projeto(destino, ["net.v"], "net_" + nome, "net_tb.v")
    return destino, plano, camadas
