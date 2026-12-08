"""The dedicated circuit of one network, with the number of multipliers asked.

siena uses it in mode dedicated: target.multipliers is the knob (how many
multipliers the whole circuit may have), target.form chooses between the two
forms, and target.skip_zeros applies to the serial one.

  layers   gera(): one hardware/modules/sys/dense.v per layer, each with its
           own multipliers, chained; the activations stay in registers.
           Dense layers only. From one multiplier per layer to the number of
           products of the network.
  serial   gera_serie(): the layers one after the other on the same
           hardware: the NPU (npu_writer.py) with the commands, weights and
           biases fixed in memory and no load port; the activations stay in
           memory. M MACs, a power of 2 (an M that is not one is rounded
           down). Takes conv1D. With skip_zeros it skips the zero weights
           (only with M = 1 and no conv1D).

Each folder written holds that circuit only, with its siena.json and a copy in
modules/ of the modules of hardware/modules/ it uses: the folder goes alone
to another machine.

With form "auto", escolhe_forma() predicts the latency of both forms with M
multipliers and keeps the lower one (on a tie, the serial one, which takes
fewer registers); a network with conv1D, or skip_zeros, only has the serial
form. The choice looks at latency only: the size of each form is in
results/sintese.md. In the serial form, more MACs than outputs in the
largest layer do not help, and in a conv1D the number of MACs must divide
the filters: M is limited to that. The layers form writes:

  net.v                 the circuit: module net_NAME, one dense per layer,
                        linked by data, valid and ready
  camadaL_pesos.hex     the memories of layer L, in the format of
  camadaL_vies.hex      hardware/modules/sys/dense.v
  net_tb.v              the testbench: the first N test samples of the
  net_x.hex, net_y.hex  network (all, when N is not given) and the outputs
                        the reference model gives for them

The planner splits the M multipliers among the layers for the lowest
latency. A layer has NM MACs (outputs in parallel) of NP products per cycle
(inputs in parallel): NM * NP multipliers and
ceil(inputs / NP) * ceil(outputs / NM) cycles, plus 3. For each layer only
the shapes where more multipliers give fewer cycles matter; at each step the
planner advances the layer where each extra multiplier saves the most
cycles, while it fits in M. The M that uses everything is the number of
products of the network: each layer in one cycle.

The .hex paths inside net.v are relative to the circuit's folder, where
simulation and synthesis run.
"""
import json
import pathlib

from . import npu_compiler as compila_npu
from . import npu_writer as escreve_npu
from .reference import camada as passa_camada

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
        raise SienaError("the layers form needs at least one multiplier per layer: %d" % len(camadas))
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


def gera(pasta, mult=None, jatos=None, saida=None):
    """escreve o circuito e o testbench; devolve a pasta escrita e o plano"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    if any(c.get("posicoes", 1) > 1 for c in camadas):
        raise SienaError("%s has conv1D layers: the layers form takes dense layers only; use the serial form"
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
         "// Description: Written by siena/dedicated.py: do not edit.",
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
              "        .RELU(%d)," % int(c["relu"]),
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


def macs_serie(camadas, mult):
    """os MACs da série para um botão `mult`: potência de 2, no máximo a que cobre a maior camada,
    e que divida os filtros de toda conv1D"""
    nm = 1 << (max(1, mult).bit_length() - 1)
    nm = min(nm, compila_npu.pot2(max(c["saidas"] for c in camadas)))
    for c in camadas:
        if compila_npu.posicoes(c) > 1:
            while c["saidas"] % nm:
                nm //= 2
    return nm


def latencia_serie(camadas, nm):
    """ciclos da série com nm MACs, da primeira entrada ao fim (sem pular pesos nulos)"""
    return compila_npu.ativacoes_entrada(camadas[0]) + sum(
        compila_npu.posicoes(c) * c["entradas"] * teto(c["saidas"], nm) + 4 for c in camadas)


def escolhe_forma(camadas, mult):
    """a forma de menor latência prevista com `mult` multiplicadores, e as duas latências"""
    serie = latencia_serie(camadas, macs_serie(camadas, mult))
    if any(compila_npu.posicoes(c) > 1 for c in camadas) or mult < len(camadas):
        return "serie", serie, None
    em_camadas = sum(ciclos(c, f) for c, f in zip(camadas, planeja(camadas, mult)))
    return ("serie" if serie <= em_camadas else "camadas"), serie, em_camadas


def gera_serie(pasta, mult=1, jatos=None, esparsa=False, dentro=None, saida=None):
    """escreve o circuito em série e o testbench; devolve a pasta, os parâmetros e os ciclos previstos.
    Com `dentro`, uma pasta dentro do projeto de outro circuito, escreve só a rede (net.v, npu.v e as
    memórias) ali, sem testbench e sem projeto próprio"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    nm = macs_serie(camadas, mult)
    npu, [(pesos, vies)] = compila_npu.dimensiona([rede], nm, esparsa)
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

    cmds = compila_npu.comandos(camadas, npu)
    (destino / "comandos.hex").write_text(hexa(cmds + [0] * (npu["LMAX"] - len(cmds)), npu["bits_comando"]), encoding="utf-8")
    (destino / "pesos.hex").write_text(palavras(pesos, pw, npu["WMAX"]), encoding="utf-8")
    (destino / "vies.hex").write_text(palavras(vies, npu["AB"], npu["BMAX"]), encoding="utf-8")

    entradas = compila_npu.ativacoes_entrada(camadas[0])
    previsto = entradas + len(pesos) + 5 * len(camadas) if esparsa else latencia_serie(camadas, nm)
    saidas = compila_npu.posicoes(camadas[-1]) * camadas[-1]["saidas"]
    xb, ab = npu["XB"], npu["AB"]
    v = ["`timescale 1ns / 1ps",
         "// " + "=" * 72 + " //",
         "// Module Name: net_%s" % nome,
         "// Description: Written by siena/dedicated.py: do not edit.",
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
    (destino / "npu.v").write_text(escreve_npu.npu_v(npu, {"dir": rel(destino), "n_inputs": entradas}), encoding="utf-8")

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
    modelo_tb = (MODELOS / "net_serial_tb.v.template").read_text(encoding="utf-8")
    for chave, valor in (("@NAME@", nome), ("@NV@", len(usados)), ("@NI@", entradas),
                         ("@NO@", saidas), ("@XB@", npu["XB"]), ("@NM@", nm)):
        modelo_tb = modelo_tb.replace(chave, str(valor))
    (destino / "net_tb.v").write_text(modelo_tb, encoding="utf-8")
    fecha_projeto(destino, ["npu.v", "net.v"], "net_" + nome, "net_tb.v")
    return destino, npu, previsto
