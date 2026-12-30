"""Dataflow with a stream input: one block of hardware per layer, one sample every K cycles.

siena uses it for architecture = "dataflow" with input = "stream"
(target.clock_mhz, target.rate_mhz, target.multiply). This is the input of
a trigger: the detector gives one sample per bunch crossing, at rate_mhz
(40 MHz at the LHC), and the accelerator runs at clock_mhz, a multiple of
it: K = clock_mhz / rate_mhz cycles per sample. It must take a sample every
K cycles without ever stopping the input, so there is no ready: the input
has a valid only. The size comes from the rate: each layer gets the fewest
multipliers that finish a sample in K cycles.

The input:

  first layer conv1D  one time step per sample (the channels of one moment,
                      one value for a calorimeter channel). The circuit keeps
                      the last W time steps in a window (hardware/modules/
                      dataflow/stream/stream_window.v), W the time steps the
                      first layer reads, and computes the network on that
                      window at every sample: one output per sample. After
                      reset the window is zeros. A conv1D of one position,
                      its kernel the whole window, is an MLP over the last
                      W samples.
  first layer dense   the whole input vector per sample.

Every layer is a hardware/modules/dataflow/stream/stream_layer.v: NM lanes of
NP products per cycle, E = ceil(jobs / NM) * ceil(terms / NP) cycles per
sample, where a dense layer has one job per output and a conv1D one per
position and filter. The planner (plan) gives each layer, on its own, the
fewest multipliers NM * NP with E <= K; on a tie, the smaller NP (a shorter
adder tree), then the smaller E. The layers work on different samples at once,
so the network takes a sample every K cycles; the latency is

    1 + sum over the layers of (E + clog2(NP) + 4) cycles.

target.multiply chooses how the products are made: "dsp" lets synthesis use
the DSP blocks; "lut" asks for logic (the instances carry use_dsp = "no" for
Vivado and multstyle = "logic" for Quartus, and siena measure runs Yosys
with -nodsp). With K = 1 every lane always sees the same weights, and
synthesis can turn each product into a multiplication by a constant.

The output folder holds:

  net.v                      the circuit: module net_NAME, the window and one
                             stream_layer per layer
  layerL_weights.hex         the memories of layer L, in the format of
  layerL_bias.hex            stream_layer.v; a layer with one word (one
                             cycle per sample, or one group) has it in
                             net.v as a constant instead
  stream_tb.v                the testbench: one sample every K cycles, every
  stream_x.hex, stream_y.hex output checked bit for bit, the rate and the
                             latency checked too

The test stream: for a conv1D network, the time steps of the test samples
one after the other (so every W-th window is a test sample, and the ones in
between mix two of them); for a dense network, the test samples. The right
output at each sample is the reference model on the window of that moment.
"""
import json
import pathlib

from . import curves
from .paths import MODELOS, SienaError, fecha_projeto, pasta_saida, rel
from .reference import ativacoes_lidas
from .reference import camada as layer_ref


def ceil_div(a, b):
    return -(-a // b)


def clog2(n):
    return (n - 1).bit_length() if n > 1 else 0


def jobs(c):
    return c.get("posicoes", 1) * c["saidas"]


def plan_layer(c, k):
    """(NM, NP) for layer c with at most k cycles per sample: the fewest multipliers"""
    nj, nk = jobs(c), c["entradas"]
    best = None
    for nm in sorted({ceil_div(nj, g) for g in range(1, nj + 1)}):
        ng = ceil_div(nj, nm)
        if ng > k:
            continue
        np_ = ceil_div(nk, k // ng)
        e = ng * ceil_div(nk, np_)
        key = (nm * np_, np_, e)
        if best is None or key < best[0]:
            best = (key, nm, np_)
    return best[1], best[2]


def plan(layers, k):
    return [plan_layer(c, k) for c in layers]


def cycles(c, shape):
    """E: cycles per sample of layer c with shape (NM, NP)"""
    nm, np_ = shape
    return ceil_div(jobs(c), nm) * ceil_div(c["entradas"], np_)


def layer_latency(c, shape):
    return cycles(c, shape) + clog2(shape[1]) + 4


def latency(layers, shapes):
    return 1 + sum(layer_latency(c, s) for c, s in zip(layers, shapes))


def describe(shapes):
    return " + ".join("%dx%d" % s for s in shapes)


def hexa(values, bits):
    digits = (bits + 3) // 4
    return "\n".join(format(v & ((1 << bits) - 1), "0%dx" % digits) for v in values) + "\n"


def layer_inputs(c):
    """the activations a layer reads from the one before, without the padding"""
    return ativacoes_lidas(c)


def memories(c, shape):
    """the weight words, the bias words and the offset table of a layer"""
    nm, np_ = shape
    nj, nk, no = jobs(c), c["entradas"], c["saidas"]
    ng, nc = ceil_div(nj, nm), ceil_div(nk, np_)
    wb, ab = c["bits_peso"], c["bits_acc"]
    step = c.get("passo", 0)
    weights, offsets = [], []
    for g in range(ng):
        for k in range(nc):
            word = 0
            for m in range(nm):
                q = g * nm + m
                for p in range(np_):
                    t = k * np_ + p
                    if q < nj and t < nk:
                        word |= (c["pesos"][q % no][t] & ((1 << wb) - 1)) << ((m * np_ + p) * wb)
                offsets.append((q // no) * step + k * np_ if q < nj else 0)
            weights.append(word)
    biases = []
    for g in range(ng):
        word = 0
        for m in range(nm):
            q = g * nm + m
            if q < nj:
                b = c["vies"][q // no][q % no] if c.get("vies_por_posicao") else c["vies"][q % no]
                word |= (b & ((1 << ab) - 1)) << (m * ab)
        biases.append(word)
    return weights, biases, offsets


def past_relu(c):
    """the LEAK, CLIP, LO and HI parameters of a layer, only those it uses (leaky ReLU, relu6, hard tanh...), and
    those of its curve (sigmoid, tanh)"""
    lines = ["        .LEAK(%d)," % c["vaza"]] if c.get("vaza") else []
    if c.get("corta"):
        lines += ["        .CLIP(1),", "        .LO(%d)," % c["corta"][0], "        .HI(%d)," % c["corta"][1]]
    return lines + curves.instance_lines(c)


def check(layers):
    # a layer may read only the first activations of the one before: the positions
    # an average pooling with no room for one more window leaves out
    for a, b in zip(layers, layers[1:]):
        if jobs(a) < layer_inputs(b) or a["bits_saida"] != b["bits_entrada"]:
            raise SienaError("layer %s gives %d activations of %d bits and %s reads %d of %d"
                             % (a["nome"], jobs(a), a["bits_saida"], b["nome"], layer_inputs(b), b["bits_entrada"]))


def input_shape(first):
    """(W, C): time steps in the window and values per sample

    A conv1D reads a window even with one position: its kernel is then the
    whole window, and it is the dense layer of an MLP over the last W samples.
    """
    if "passo" in first:
        c = first["passo"]
        return layer_inputs(first) // c, c
    return 1, first["entradas"]


def stream(network, layers, n):
    """the test stream (one list of C values per sample) and the right output at each sample"""
    w, c = input_shape(layers[0])
    samples = network["jatos"][:n]
    if w == 1:
        steps = [list(s) for s in samples]
    else:
        steps = [s[i:i + c] for s in samples for i in range(0, len(s), c)]
    outputs = []
    for t in range(len(steps)):
        window = [v for step in ([[0] * c] * (w - 1 - t) + steps[max(0, t - w + 1):t + 1]) for v in step]
        a = window
        for lay in layers:
            a = layer_ref(a, lay)
        outputs.append(a)
    return steps, outputs


def write(folder, k, clock_mhz, rate_mhz, multiply="dsp", samples=None, out=None):
    """writes the circuit and the testbench; returns the output folder, the plan and the latency"""
    folder = pathlib.Path(folder)
    network = json.load(open(folder / "rede_fixa.json", encoding="utf-8"))
    layers = network["camadas"]
    check(layers)
    shapes = plan(layers, k)
    lat = latency(layers, shapes)
    name = folder.name
    dest = pasta_saida(out, "%s_stream_k%d" % (name, k))
    w, c = input_shape(layers[0])
    xb = layers[0]["bits_entrada"]
    last = layers[-1]
    yn, yb = jobs(last), last["bits_saida"]
    mults = sum(nm * np_ for nm, np_ in shapes)

    v = ["`timescale 1ns / 1ps",
         "// " + "=" * 72 + " //",
         "// Module Name: net_%s" % name,
         "// Description: Written by siena/dataflow_stream.py: do not edit.",
         "//              Network %s as a stream: one sample every %d cycles, %s MHz clock" % (name, k, clock_mhz),
         "//              for %s MHz of samples. %d multipliers (%s), products in %s."
         % (rate_mhz, mults, describe(shapes), "DSP blocks" if multiply == "dsp" else "logic"),
         "//              Latency: %d cycles from in_valid to out_valid." % lat,
         "//              Input: %s; in_valid every %d cycles or more, never fewer."
         % ("one time step of %d values, the window keeps %d" % (c, w) if w > 1 else "the whole vector", k),
         "// " + "=" * 72 + " //",
         "module net_%s (" % name,
         "    input                  clk,",
         "    input                  rst,",
         "    input  %-15s x,           // %d values of %d bits" % ("[%d:0]" % (c * xb - 1), c, xb),
         "    input                  in_valid,",
         "    output %-15s y,           // %d outputs of %d bits" % ("[%d:0]" % (yn * yb - 1), yn, yb),
         "    output                 out_valid",
         ");", "",
         "// Auxiliar Wires",
         "    wire [%d:0] a0;" % (w * c * xb - 1),
         "    wire v0;"]
    for i, lay in enumerate(layers[:-1], 1):
        v += ["    wire [%d:0] a%d;" % (jobs(lay) * lay["bits_saida"] - 1, i), "    wire v%d;" % i]
    v += ["", "// Instances",
          "    stream_window #(",
          "        .W(%d)," % w,
          "        .C(%d)," % c,
          "        .XB(%d)" % xb,
          "    ) u_window (",
          "        .clk(clk),",
          "        .rst(rst),",
          "        .in_valid(in_valid),",
          "        .x(x),",
          "        .win(a0),",
          "        .out_valid(v0)",
          "    );", ""]
    attribute = '    (* use_dsp = "no", multstyle = "logic" *)' if multiply == "lut" else None
    for i, (lay, shape) in enumerate(zip(layers, shapes), 1):
        nm, np_ = shape
        weights, biases, offsets = memories(lay, shape)
        wfile, bfile = dest / ("layer%d_weights.hex" % i), dest / ("layer%d_bias.hex" % i)
        wbits, bbits = nm * np_ * lay["bits_peso"], nm * lay["bits_acc"]
        # one word: a constant in net.v (see stream_layer.v); more: a memory
        if len(weights) > 1:
            wfile.write_text(hexa(weights, wbits), encoding="utf-8")
        if len(biases) > 1:
            bfile.write_text(hexa(biases, bbits), encoding="utf-8")
        ni = layer_inputs(lay)
        padl = lay.get("preenche", 0)
        nx = max(ni + 2 * padl, max(offsets) + np_)
        ob = max(1, nx.bit_length())
        offs = sum(o << (j * ob) for j, o in enumerate(offsets))
        offs_bits = len(offsets) * ob
        final = i == len(layers)
        v += ["    // %s: %d jobs of %d terms, %d lanes of %d products, %d cycles per sample, latency %d"
              % (lay["nome"], jobs(lay), lay["entradas"], nm, np_, cycles(lay, shape), layer_latency(lay, shape))]
        if attribute:
            v.append(attribute)
        v += ["    stream_layer #(",
              "        .NI(%d)," % ni,
              "        .NK(%d)," % lay["entradas"],
              "        .NJ(%d)," % jobs(lay),
              "        .NM(%d)," % nm,
              "        .NP(%d)," % np_,
              "        .PADL(%d)," % padl,
              "        .NX(%d)," % nx,
              "        .OB(%d)," % ob,
              "        .OFFS(%d'h%x)," % (offs_bits, offs),
              "        .XB(%d)," % lay["bits_entrada"],
              "        .WB(%d)," % lay["bits_peso"],
              "        .AB(%d)," % lay["bits_acc"],
              "        .YB(%d)," % lay["bits_saida"],
              "        .SHIFT(%d)," % lay["desloca"],
              "        .RELU(%d)," % int(lay["relu"])] + past_relu(lay) + [
              ('        .WEIGHTS_FILE("%s"),' % rel(wfile)) if len(weights) > 1 else
              "        .WEIGHTS(%d'h%x)," % (wbits, weights[0]),
              ('        .BIAS_FILE("%s")' % rel(bfile)) if len(biases) > 1 else
              "        .BIASES(%d'h%x)" % (bbits, biases[0]),
              "    ) u_layer%d (" % i,
              "        .clk(clk),",
              "        .rst(rst),",
              "        .x(a%d%s)," % (i - 1, "" if i == 1 or jobs(layers[i - 2]) == ni else
                                    "[%d:0]" % (ni * lay["bits_entrada"] - 1)),
              "        .in_valid(v%d)," % (i - 1),
              "        .y(%s)," % ("y" if final else "a%d" % i),
              "        .out_valid(%s)" % ("out_valid" if final else "v%d" % i),
              "    );", ""]
    v += ["endmodule", ""]
    (dest / "net.v").write_text("\n".join(v), encoding="utf-8")

    steps, outputs = stream(network, layers, samples)
    (dest / "stream_x.hex").write_text(
        hexa([sum((x & ((1 << xb) - 1)) << (i * xb) for i, x in enumerate(s)) for s in steps], c * xb), encoding="utf-8")
    (dest / "stream_y.hex").write_text(
        hexa([sum((y & ((1 << yb) - 1)) << (i * yb) for i, y in enumerate(o)) for o in outputs], yn * yb),
        encoding="utf-8")
    tb = (MODELOS / "stream_tb.v.template").read_text(encoding="utf-8")
    for key, value in (("@NAME@", name), ("@NS@", len(steps)), ("@NX@", c), ("@XB@", xb), ("@NO@", yn),
                       ("@YB@", yb), ("@K@", k), ("@LAT@", lat)):
        tb = tb.replace(key, str(value))
    (dest / "stream_tb.v").write_text(tb, encoding="utf-8")
    fecha_projeto(dest, ["net.v"], "net_" + name, "stream_tb.v")
    return dest, shapes, lat
