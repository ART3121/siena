"""How to connect a generated accelerator: its ports, its numbers and one sample, cycle by cycle.

describe(cfg, made, folder) gives the interface of what `siena generate` wrote, as data (siena.json,
"interface"); markdown(i) writes it for people (report.md, section "How to connect"); and
write_helpers(folder, i) writes siena_io.py and siena_io.h next to the Verilog, which turn the real
numbers of the network into the integers of the ports and back.

The numbers. Inside the accelerator every value is a signed integer n that stands for n / 2**F, F
the fraction bits. The input of the network is round(x * 2**F) limited to the range of its first
layer (input_bits); an output is the word read from the port as a signed integer, divided by 2**F
of the output. The fraction of the output comes from the network: the input's, plus the weight
fraction of each layer, minus the shift of that layer (with the quantizers of SIENA it is the
input's). A network prepared by `siena prepare` also says, in rede_fixa.json, what x is: the
shape of the input and, with --normalize, the offset and scale applied to the raw value first.

Every architecture has one clock, clk, and rst, active high and synchronous. What changes is how
a sample goes in and comes out:

  npu, fixed      x_data one input per transfer (x_valid, x_ready), the outputs in groups of
                  NM on y_data (y_valid, one cycle, no ready), done at the end
  npu, loadable   the same, plus the load port (cfg_*) that writes the network into the NPU
  dataflow        the whole sample on x (in_valid, in_ready), the outputs on y (out_valid,
  handshake       out_ready)
  dataflow        one time step (or the whole vector) on x with in_valid, every K cycles or
  stream          more, never fewer; the outputs on y with out_valid, a fixed latency later
  npu on SAPHO    the ports of a SAPHO processor: the program reads the inputs on in (req_in)
                  and writes the outputs on out (out_en)
"""
import json
import pathlib
import re

from . import dataflow_stream, npu_compiler
from .config import NETWORK
from .paths import le_marca

HELPER_PY = "siena_io.py"
HELPER_H = "siena_io.h"

# the test vectors of each testbench: inputs and right outputs, in the integers of the ports
VECTORS = {"net_tb.v": ("net_x.hex", "net_y.hex"), "stream_tb.v": ("stream_x.hex", "stream_y.hex"),
           "sapho_npu_tb.v": ("x.hex", "y.hex"), "npu_tb.v": ("npu_script.hex", None)}


def fractions(network):
    """the fraction bits of the input and of the output; None when the network file does not say"""
    layers = network["camadas"]
    fa, fw = network.get("fracao_ativacoes"), network.get("fracao_pesos")
    if fa is None or fw is None:
        return None, None
    weights = fw if isinstance(fw, list) else [fw] * len(layers)
    f = fa
    for layer, w in zip(layers, weights):
        f = f + w - layer["desloca"]
    return fa, f


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def read_network(cfg):
    return json.loads((cfg.network / NETWORK).read_text(encoding="utf-8"))


def what_x_is(network, first, per_sample=None):
    """the inputs of a sample in order, in words"""
    entry = network.get("entrada", {})
    shape = entry.get("forma")
    if entry.get("pytorch"):
        dims = "(%s%s)" % (", ".join(str(d) for d in shape), "," if len(shape) == 1 else "") if shape else "?"
        if entry.get("ordem"):
            gloss = ""
            if shape and len(shape) == 2 and entry["ordem"] == canonical_order(shape):
                gloss = " (the shape is channels by positions: input k is position k // %d, channel k %% %d)" % (
                    shape[0], shape[0])
            order = ("input k of the port is x.reshape(-1)[INPUT_ORDER[k]], x the input of the PyTorch model for one "
                     "sample, of shape %s: the accelerator reads the sequence position by position, with the channels "
                     "of a position together%s. `to_hardware` of siena_io takes x.reshape(-1) and puts it in this "
                     "order" % (dims, gloss))
        else:
            order = ("input k is element k of x.reshape(-1), x the input of the PyTorch model for one sample, of "
                     "shape %s" % dims)
    elif shape and len(shape) == 1:
        order = "input k is element k of the model's input (a vector of %d)" % shape[0]
    elif shape and len(shape) == 2:
        t, c = shape
        order = ("input k is time step k // %d, channel k %% %d (a (%d, %d) array flattened row by row, as "
                 "numpy's reshape does)" % (c, c, t, c)) if c > 1 else \
                "input k is time step k of the window, the oldest first"
    elif first.get("posicoes", 1) > 1:
        order = ("in the order of the model's input flattened position by position, with the channels of "
                 "a position together (Keras channels last)")
    else:
        order = "input k is feature k of the model's input, in the order of training"
    if per_sample:
        order = per_sample
    if entry.get("normaliza"):
        meaning = ("x is the model's input normalized: (raw - offset[k]) / scale[k], with the offset and "
                   "scale of `siena prepare --normalize` (siena_io does it)")
    elif entry.get("descricao"):
        meaning = "x is " + entry["descricao"]
    elif entry:
        meaning = "x is the input of the trained model, in the units it was trained with"
    elif "normaliza" in network.get("origem", ""):
        meaning = ("x is each feature normalized, (raw - mean) / std, with the mean and std of the data the "
                   "network was quantized with (tools/quantiza_rede.py). This network file does not keep them: "
                   "normalize with the same numbers before converting")
    else:
        meaning = ("x is the input the network in fixed point was made for. This network does not say more "
                   "than where it came from: %s" % network.get("origem", "?"))
    return order, meaning


def canonical_order(shape):
    """the order in which the network reads a (channels, positions) PyTorch sample: position by position"""
    c, t = shape
    return [(k % c) * t + k // c for k in range(c * t)]


def ports_npu(xb, nm, ab):
    ports = [("clk", "in", 1, "the clock; every port is sampled at its rising edge"),
             ("rst", "in", 1, "reset, active high and synchronous: hold it high for at least one clock")]
    if ab:
        ports += [("cfg_we", "in", 1, "load: writes cfg_data at the rising edge"),
                  ("cfg_sel", "in", 2, "load: the memory written (0 commands, 1 weights, 2 biases, 3 the "
                                       "number of inputs)"),
                  ("cfg_addr", "in", 24, "load: the address"),
                  ("cfg_data", "in", ab, "load: the word")]
    ports += [("x_valid", "in", 1, "an input is on x_data"),
              ("x_data", "in", xb, "one input, a signed integer"),
              ("x_ready", "out", 1, "the NPU takes inputs: x_data is taken at a rising edge with x_valid and "
                                    "x_ready both 1"),
              ("y_valid", "out", 1, "one cycle per group of outputs: y_data holds the group in that cycle"),
              ("y_data", "out", nm * xb, "the group: %s of %d bits, output g*%d + m in bits [m*%d +: %d]"
               % (plural(nm, "output"), xb, nm, xb, xb) if nm > 1 else "one output, a signed integer"),
              ("done", "out", 1, "one cycle, after the last output of the sample")]
    return ports


def describe(cfg, made, folder):
    """the interface of the accelerator in `folder`, as data"""
    network = read_network(cfg)
    layers = network["camadas"]
    first, last = layers[0], layers[-1]
    f_in, f_out = fractions(network)
    project = le_marca(folder)["project"]
    n_in = npu_compiler.ativacoes_entrada(first)
    n_out = npu_compiler.posicoes(last) * last["saidas"]
    i = {"top": made["top"], "file": None, "architecture": cfg.architecture}
    steps = []
    per_sample = None
    if cfg.architecture == "npu" and made.get("host") == "sapho":
        nb = made["word_bits"]
        i.update(file="system.v", input_port_bits=nb, output_port_bits=nb, output_bits=made["port_bits"],
                 ports=[("clk", "in", 1, "the clock of the processor and of the NPU"),
                        ("rst", "in", 1, "reset, active high and synchronous"),
                        ("in", "in", nb, "the input the program reads with in(0), a signed integer"),
                        ("out", "out", nb, "the output the program writes with out(0, ...), a signed integer"),
                        ("req_in", "out", 1, "the program reads in in this cycle"),
                        ("out_en", "out", 1, "the program writes out in this cycle")])
        steps = ["Hold rst high for a few clocks, then low: the processor %s starts its program." % made["processor"],
                 "Keep the next input on `in`. At every rising edge with req_in = 1 the processor takes it: "
                 "move to the next input after that edge. A sample is %s, in order." % plural(n_in, "input"),
                 "The processor hands them to the NPU over the link, waits for the NPU and takes the outputs "
                 "back.",
                 "At every rising edge with out_en = 1, `out` holds the next output: %s per sample, in order."
                 % n_out,
                 "Then the program reads the next sample's inputs: the same again."]
        timing = "The cycles of one sample, from the first req_in to the last out_en, are in the Test section."
    elif cfg.architecture == "npu":
        loadable = made["loadable"]
        nm = made["macs"]
        xb = made["envelope"]["XB"] if loadable else made["port_bits"]
        i.update(file="npu.v" if loadable else "net.v", input_port_bits=xb, output_port_bits=xb, output_bits=xb,
                 ports=ports_npu(xb, nm, made["envelope"]["AB"] if loadable else 0))
        steps = ["Hold rst high for at least one clock, then low."]
        if loadable:
            steps.append("Load the network: write every line of its load file (below), one line per clock, "
                         "with cfg_we = 1. A new network: a rst pulse, then its load.")
        steps += ["Put the first input on x_data with x_valid = 1. It is taken at the rising edge where x_ready "
                  "is 1 too; then put the next one. A sample is %s, one per transfer, in order." % plural(n_in, "input"),
                  "After the last input x_ready goes to 0 and the NPU computes the layers one after the other.",
                  ("The outputs leave as the last layer is computed: in each cycle with y_valid = 1, y_data holds "
                   "the next group of %d (the last group may have fewer; its other lanes carry no output). "
                   "There is no ready: capture y_data in that cycle." % nm) if nm > 1 else
                  "The outputs leave one per cycle with y_valid = 1, in order: %s per sample. There is no "
                  "ready: capture y_data in that cycle." % n_out,
                  "done is 1 for one cycle after the last output, and x_ready is 1 again: the next sample can "
                  "go in."]
        timing = ("Latency: %d cycles from the first input taken to done (predicted by the generator; siena "
                  "test measures it). The next sample waits for done." % made["predicted_latency"]) if not loadable else \
                 "The cycles per sample of each network are in the Test section."
    elif made["input"] == "stream":
        w, c = dataflow_stream.input_shape(first)
        xb, yb = first["bits_entrada"], last["bits_saida"]
        yn = dataflow_stream.jobs(last)
        k = made["interval"]
        n_out = yn
        n_in = c                                # on the port: one time step, or the whole vector
        per_sample = ("each sample on x is one time step: %s (value k is channel k), and the accelerator keeps "
                      "the last %d time steps as the window the network reads, the oldest first"
                      % (plural(c, "value"), w)) if w > 1 else None
        i.update(file="net.v", input_port_bits=xb, output_port_bits=yb, output_bits=yb,
                 ports=[("clk", "in", 1, "the clock: %d MHz in the configuration" % cfg.target["clock_mhz"]),
                        ("rst", "in", 1, "reset, active high and synchronous"),
                        ("x", "in", c * xb, "one sample: %s of %d bits, value k in bits [k*%d +: %d]"
                         % (plural(c, "value"), xb, xb, xb)),
                        ("in_valid", "in", 1, "a sample is on x: 1 for one cycle, every %d cycles or more" % k),
                        ("y", "out", yn * yb, "the outputs: %s of %d bits, output j in bits [j*%d +: %d]"
                         % (plural(yn, "output"), yb, yb, yb)),
                        ("out_valid", "out", 1, "one cycle: y holds the outputs of one sample")])
        steps = ["Hold rst high for at least one clock, then low.%s" % (
                     " The window starts as zeros." if w > 1 else ""),
                 "Put each sample on x with in_valid = 1 for one cycle. Samples come every %d cycles or more, "
                 "never fewer; there is no ready, and the accelerator never makes the input wait." % k,
                 ("Every sample gives one result: out_valid is 1 for one cycle, %d cycles after its in_valid, "
                  "with y computed on the window of the last %d time steps." % (made["predicted_latency"], w))
                 if w > 1 else
                 "Every sample gives one result: out_valid is 1 for one cycle, %d cycles after its in_valid."
                 % made["predicted_latency"],
                 "There is no ready on the output either: capture y in that cycle."]
        timing = ("Latency: %d cycles (%s ns at %d MHz), the same for every sample; a sample every %d cycles."
                  % (made["predicted_latency"], made["latency_ns"], cfg.target["clock_mhz"], k))
    else:
        xb, yb = first["bits_entrada"], last["bits_saida"]
        i.update(file="net.v", input_port_bits=xb, output_port_bits=yb, output_bits=yb,
                 ports=[("clk", "in", 1, "the clock; every port is sampled at its rising edge"),
                        ("rst", "in", 1, "reset, active high and synchronous"),
                        ("x", "in", n_in * xb, "the sample: %s of %d bits, input k in bits [k*%d +: %d]"
                         % (plural(n_in, "input"), xb, xb, xb)),
                        ("in_valid", "in", 1, "a sample is on x"),
                        ("in_ready", "out", 1, "the accelerator takes a sample: at a rising edge with in_valid "
                                               "and in_ready both 1"),
                        ("y", "out", n_out * yb, "the outputs: %s of %d bits, output j in bits [j*%d +: %d]"
                         % (plural(n_out, "output"), yb, yb, yb)),
                        ("out_valid", "out", 1, "the outputs of a sample are on y"),
                        ("out_ready", "in", 1, "you take them: at a rising edge with out_valid and out_ready "
                                               "both 1; hold it at 1 to never stop the accelerator")])
        steps = ["Hold rst high for at least one clock, then low.",
                 "Put a sample on x (all its inputs at once) with in_valid = 1. It is taken at the rising edge "
                 "where in_ready is 1 too. The next sample can follow as soon as in_ready is 1 again: the layers "
                 "work on different samples at the same time.",
                 "The outputs of a sample come out on y with out_valid = 1, in the order the samples went in. "
                 "They stay until a rising edge with out_ready = 1 takes them.",
                 "If out_ready stays 0, the accelerator stops taking samples when it is full: nothing is lost."]
        timing = ("Latency: %d cycles from the sample taken to out_valid, and a new sample every %d cycles while "
                  "out_ready is 1 (predicted by the generator; siena test measures both)."
                  % (made["predicted_latency"], made["predicted_interval"]))

    order, meaning = what_x_is(network, first, per_sample)
    i["input"] = {"count": n_in, "bits": first["bits_entrada"], "fraction": f_in, "order": order,
                  "meaning": meaning, "normalize": network.get("entrada", {}).get("normaliza"),
                  "index": network.get("entrada", {}).get("ordem")}
    i["output"] = {"count": n_out, "fraction": f_out,
                   "classes": network.get("saida", {}).get("classes") or network.get("ordem_saidas"),
                   "index": network.get("saida", {}).get("ordem")}
    i["steps"] = steps
    i["timing"] = timing
    i["sources"] = list(project["sources"])
    i["processors"] = list(project.get("processors", []))
    if project.get("processors"):
        i["sources"] = ["%s/%s/%s.v" % (p, p, p) for p in project["processors"]] + i["sources"]
    tb = made.get("testbench")
    vectors = [v for v in VECTORS.get(tb, ()) if v]
    i["vectors"] = list(VECTORS.get(tb, (None, None)))
    i["memories"] = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.hex")
                           if p.relative_to(folder).as_posix() not in vectors
                           and not p.relative_to(folder).as_posix().startswith(".siena"))
    if cfg.architecture == "npu" and made.get("loadable"):
        i["load_files"] = write_load_files(folder, made)
    return i


def write_load_files(folder, made):
    """load_NETWORK.txt for each network of a loadable NPU: the writes of its load, from the testbench
    script (npu_compiler.py): one line per clock, cfg_sel cfg_addr cfg_data, in hexadecimal"""
    records = (folder / "npu_script.hex").read_text(encoding="utf-8").split()
    names = list(made["networks"])
    files, lines, n = [], None, -1
    sel = {1: 0, 2: 1, 3: 2, 8: 3}
    ab = made["envelope"]["AB"]
    digits = (ab + 3) // 4
    for r in records:
        v = int(r, 16)
        op, addr, data = v >> 68, (v >> 44) & ((1 << 24) - 1), v & ((1 << 44) - 1)
        if op == 7:
            if lines is not None:
                files.append(save_load(folder, names[n], lines))
            n += 1
            lines = [] if addr == 0 else None
        elif op in sel and lines is not None:
            lines.append("%d %06x %0*x" % (sel[op], addr, digits, data & ((1 << ab) - 1)))
    return files


def save_load(folder, name, lines):
    f = "load_%s.txt" % name
    head = ["# The load of network %s into the NPU: one line per clock with cfg_we = 1." % name,
            "# cfg_sel cfg_addr cfg_data, in hexadecimal. Written by siena generate: do not edit."]
    (pathlib.Path(folder) / f).write_text("\n".join(head + lines) + "\n", encoding="utf-8")
    return f


def scale_text(f):
    return "1" if f == 0 else "%d (2^%d)" % (1 << f, f) if f > 0 else "2^%d" % f


def number_rows(i):
    """the rows of the numbers table: input and output"""
    rows = []
    inp, out = i["input"], i["output"]
    fi, fo = inp["fraction"], out["fraction"]
    lo, hi = -(1 << (inp["bits"] - 1)), (1 << (inp["bits"] - 1)) - 1
    rng = ("from %g to %g" % (lo / 2.0 ** fi, hi / 2.0 ** fi)) if fi is not None else "?"
    rows.append("| input | %d | %d bits on the port; the value takes %d | %s | x = n / %s, %s |"
                % (inp["count"], i["input_port_bits"], inp["bits"], "?" if fi is None else fi,
                   "?" if fi is None else scale_text(fi), rng))
    rows.append("| output | %d | %d | %s | y = word as a signed %d-bit integer / %s |"
                % (out["count"], i["output_port_bits"], "?" if fo is None else fo, i["output_port_bits"],
                   "?" if fo is None else scale_text(fo)))
    return rows


def instance(i):
    names = [p[0] for p in i["ports"]]
    width = max(len(n) for n in names)
    lines = ["%s u_net (" % i["top"]]
    for k, n in enumerate(names):
        lines.append("    .%s(%s)%s" % (n.ljust(width), n, "," if k < len(names) - 1 else ""))
    return lines + [");"]


def markdown(i):
    """the section "How to connect" of report.md"""
    inp, out = i["input"], i["output"]
    fi, fo = inp["fraction"], out["fraction"]
    lines = ["## How to connect", "",
             "`%s`, in `%s`, is the top module. Add these sources to your project, in this order:" % (i["top"], i["file"]),
             ""]
    lines += ["    " + " ".join(i["sources"]), ""]
    if i["memories"]:
        lines += ["The memories are read from files, by a path relative to this folder: %s. In Quartus or "
                  "Vivado, add this folder to the search path, or copy them next to the project, keeping the "
                  "subfolders." % ", ".join("`%s`" % m for m in i["memories"][:12]
                                            ) + (" and %d more" % (len(i["memories"]) - 12) if len(i["memories"]) > 12 else ""),
                  ""]
    if i.get("processors"):
        lines += ["The SAPHO processor is written by YANC when `siena test` or `siena measure` runs; it also "
                  "needs YANC's library (the `SAPHO/` folder of YANC) and the memory files YANC writes, which "
                  "siena test copies to this folder.", ""]
    lines += ["### Ports", "", "| port | direction | bits | what it is |", "|---|---|---|---|"]
    lines += ["| `%s` | %s | %d | %s |" % (n, d, b, t) for n, d, b, t in i["ports"]]
    lines += ["", "### Numbers", "",
              "Every value is a signed integer n (two's complement) that stands for n / 2^F, F the fraction bits.",
              "", "| | count | bits | fraction bits F | real value |", "|---|---|---|---|---|"]
    lines += number_rows(i)
    if i.get("load_files"):
        lines += ["", "These are the numbers of the first network of the family; each network has its own, in its "
                      "`rede_fixa.json` (`fracao_ativacoes`), and its own `siena run` report says them."]
    lines += ["",
              "To the port: n = round(x * 2^%s), limited to the %d-bit range of the input, and sign-extended to "
              "the port. From the port: the word read as a signed integer, divided by 2^%s. `%s` and `%s`, in "
              "this folder, do both." % ("?" if fi is None else fi, inp["bits"], "?" if fo is None else fo,
                                         HELPER_PY, HELPER_H), "",
              "- The inputs, in order: %s." % inp["order"],
              "- What x is: %s." % inp["meaning"].rstrip(".")]
    if out.get("index"):
        lines.append("- The outputs, in order: output k of the port is y.reshape(-1)[OUTPUT_ORDER[k]], y the output "
                     "of the PyTorch model for one sample, since the accelerator gives the sequence position by "
                     "position. `from_hardware` of siena_io, given the words of one sample, puts them back in the "
                     "order of the model.")
    if out["classes"]:
        lines.append("- The outputs are the scores of the classes, in this order%s: %s. The class is the output "
                     "with the largest value." % (" (the model's, after from_hardware)" if out.get("index") else "",
                                                  ", ".join(str(c) for c in out["classes"])))
    vx, vy = i["vectors"]
    if vx and vy:
        lines.append("- An example: `%s` has the inputs of the test samples as these integers (one per line, "
                     "hexadecimal, two's complement), and `%s` the outputs the accelerator gives for them."
                     % (vx, vy))
    lines += ["", "### One sample, cycle by cycle", ""]
    lines += ["%d. %s" % (k + 1, s) for k, s in enumerate(i["steps"])]
    lines += ["", i["timing"]]
    if i.get("load_files"):
        lines += ["", "### Loading a network", "",
                  "Each network the NPU runs has a load file: %s. Each line is one write: hold cfg_we = 1 for one "
                  "clock with cfg_sel, cfg_addr and cfg_data as the line says (hexadecimal)."
                  % ", ".join("`%s`" % f for f in i["load_files"])]
    lines += ["", "### Instance", "", "```verilog"] + instance(i) + ["```"]
    return lines


# ---------------------------------------------------------------------------------------------
# siena_io.py and siena_io.h


def ident(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def py_value(v):
    return "None" if v is None else repr(v)


def write_helpers(folder, i, name):
    """siena_io.py and siena_io.h: the numbers of the network to the integers of the ports, and back"""
    inp, out = i["input"], i["output"]
    if inp["fraction"] is None or out["fraction"] is None:
        return []
    norm = inp["normalize"] or {}
    classes = out["classes"]
    in_index, out_index = inp.get("index"), out.get("index")
    py = PY.format(name=name, n_in=inp["count"], in_bits=inp["bits"], in_frac=inp["fraction"],
                   in_port=i["input_port_bits"], n_out=out["count"], out_bits=i["output_bits"],
                   out_frac=out["fraction"], out_port=i["output_port_bits"],
                   offset=py_value(norm.get("media")), scale=py_value(norm.get("desvio")),
                   classes=py_value(list(classes) if classes else None),
                   in_order=py_value(list(in_index) if in_index else None),
                   out_order=py_value(list(out_index) if out_index else None))
    (pathlib.Path(folder) / HELPER_PY).write_text(py, encoding="utf-8")
    p = ident(name).upper()
    lo = ident(name).lower()
    norm_c = ""
    if norm:
        norm_c = ("static const double %s_OFFSET[%d] = {%s};\nstatic const double %s_SCALE[%d] = {%s};\n"
                  % (p, inp["count"], ", ".join(repr(float(v)) for v in norm["media"]),
                     p, inp["count"], ", ".join(repr(float(v)) for v in norm["desvio"])))
    classes_c = ""
    if classes:
        classes_c = "static const char *const %s_CLASSES[%d] = {%s};\n" % (
            p, len(classes), ", ".join('"%s"' % str(c).replace('"', '\\"') for c in classes))
    orders_c = ""
    if in_index:
        orders_c += "static const int %s_input_order[%d] = {%s};\n" % (lo, inp["count"], ", ".join(str(k) for k in in_index))
    if out_index:
        orders_c += "static const int %s_output_order[%d] = {%s};\n" % (lo, out["count"], ", ".join(str(k) for k in out_index))
    h = H.format(name=name, P=p, p=lo, n_in=inp["count"], in_bits=inp["bits"], in_frac=inp["fraction"],
                 in_port=i["input_port_bits"], n_out=out["count"], out_frac=out["fraction"],
                 out_port=i["output_port_bits"], norm=norm_c, classes=classes_c, orders=orders_c,
                 normalize=("x = (x - %s_OFFSET[k]) / %s_SCALE[k];" % (p, p)) if norm else
                 "/* the network takes x as it is: no normalization */",
                 x_index="%s_input_order[k]" % lo if in_index else "k",
                 x_note="; with a PyTorch model, its input flattened, x.reshape(-1)" if in_index else "",
                 y_index="%s_output_order[k]" % lo if out_index else "k",
                 y_note=", in the order of the model's output" if out_index else "",
                 argmax=ARGMAX_C.format(P=p, p=lo) if classes else "")
    (pathlib.Path(folder) / HELPER_H).write_text(h, encoding="utf-8")
    return [HELPER_PY, HELPER_H]


PY = '''"""The numbers of accelerator {name}, to its ports and back. Written by siena generate: do not edit.

    import siena_io
    n = siena_io.to_hardware([...])          # the real inputs of one sample -> the signed integers of the port
    y = siena_io.from_hardware(words)        # the words read from the output port -> the real outputs

From the command line:

    python siena_io.py in X1 X2 ...          the input words of one sample, in hexadecimal
    python siena_io.py out W1 W2 ...         the real outputs of the words read (hexadecimal)
    python siena_io.py check                 converts the test samples of this folder and back

Rounding is to the nearest, ties to even (Python's round, numpy's rint): the same as siena prepare.
"""
import pathlib
import sys

NAME = "{name}"
INPUTS = {n_in}                 # inputs per sample
INPUT_BITS = {in_bits}             # an input is a signed integer of INPUT_BITS bits ...
INPUT_FRACTION = {in_frac}          # ... that stands for n / 2**INPUT_FRACTION
INPUT_PORT_BITS = {in_port}        # the bits of one input on the port (sign-extended)
OUTPUTS = {n_out}                # outputs per sample
OUTPUT_BITS = {out_bits}            # an output is a signed integer of OUTPUT_BITS bits ...
OUTPUT_FRACTION = {out_frac}         # ... that stands for n / 2**OUTPUT_FRACTION
OUTPUT_PORT_BITS = {out_port}       # the bits of one output on the port (sign-extended)
OFFSET = {offset}              # with siena prepare --normalize: x = (raw - OFFSET[k]) / SCALE[k]
SCALE = {scale}
CLASSES = {classes}             # the class of each output, when the network classifies
INPUT_ORDER = {in_order}         # with a PyTorch model: input k of the port is x.reshape(-1)[INPUT_ORDER[k]]
OUTPUT_ORDER = {out_order}        # ... and output k of the port is y.reshape(-1)[OUTPUT_ORDER[k]]


def to_hardware(values):
    """the real inputs of one sample (INPUTS values; with INPUT_ORDER, the model's input flattened,
    x.reshape(-1)) -> the signed integers to put on the port, in the order of the port"""
    if len(values) != INPUTS:
        raise ValueError("a sample has %d inputs, and %d were given" % (INPUTS, len(values)))
    if INPUT_ORDER is not None:
        values = [values[k] for k in INPUT_ORDER]
    if OFFSET is not None:
        values = [(x - OFFSET[k]) / SCALE[k] for k, x in enumerate(values)]
    return [fixed(x) for x in values]


def fixed(x):
    """one value (already normalized, when the network asks for it) -> its signed integer"""
    lo, hi = -(1 << (INPUT_BITS - 1)), (1 << (INPUT_BITS - 1)) - 1
    return min(hi, max(lo, round(x * 2 ** INPUT_FRACTION)))


def word(n, bits=INPUT_PORT_BITS):
    """a signed integer as the unsigned word of the port (two's complement)"""
    return n & ((1 << bits) - 1)


def signed(w, bits=OUTPUT_PORT_BITS):
    """a word read from the port as a signed integer"""
    w &= (1 << bits) - 1
    return w - (1 << bits) if w >> (bits - 1) else w


def from_hardware(words):
    """the words read from the output port -> the real outputs (with OUTPUT_ORDER, the words of one
    sample, put back in the order of the model's output)"""
    y = [signed(w) / 2 ** OUTPUT_FRACTION for w in words]
    if OUTPUT_ORDER is not None:
        if len(y) != OUTPUTS:
            raise ValueError("a sample has %d outputs, and %d were given" % (OUTPUTS, len(y)))
        model = [0.0] * OUTPUTS
        for k, j in enumerate(OUTPUT_ORDER):
            model[j] = y[k]
        y = model
    return y


def pack(integers, bits):
    """integers side by side on one bus, the first in the lowest bits (the x and y of a dataflow)"""
    bus = 0
    for k, n in enumerate(integers):
        bus |= word(n, bits) << (k * bits)
    return bus


def unpack(bus, count, bits):
    """the words of a bus, the first from the lowest bits"""
    return [(bus >> (k * bits)) & ((1 << bits) - 1) for k in range(count)]


def predicted_class(outputs):
    """the class with the largest output (a network that classifies)"""
    k = max(range(len(outputs)), key=lambda j: outputs[j])
    return CLASSES[k] if CLASSES else k


def _check():
    """the test samples of this folder: the integers of the port, as reals, and back"""
    here = pathlib.Path(__file__).resolve().parent
    for x_file, y_file, x_bits, y_bits in (("net_x.hex", "net_y.hex", INPUT_PORT_BITS, OUTPUT_PORT_BITS),
                                           ("stream_x.hex", "stream_y.hex", INPUT_PORT_BITS, OUTPUT_PORT_BITS),
                                           ("x.hex", "y.hex", INPUT_PORT_BITS, OUTPUT_PORT_BITS)):
        if (here / x_file).exists():
            break
    else:
        print("no test samples in this folder")
        return 1
    xs = [signed(int(t, 16), x_bits) for t in (here / x_file).read_text().split()]
    bad = 0
    for s in range(len(xs) // INPUTS):
        n = xs[s * INPUTS:(s + 1) * INPUTS]
        x = [v / 2 ** INPUT_FRACTION for v in n]
        if INPUT_ORDER is not None and OFFSET is None:
            model = [0.0] * INPUTS          # the sample as the model takes it, flattened
            for k, j in enumerate(INPUT_ORDER):
                model[j] = x[k]
            back = to_hardware(model)
        else:
            back = [fixed(v) for v in x]
        if back != n:
            bad += 1
    ws = [int(t, 16) for t in (here / y_file).read_text().split()]
    ys = from_hardware(ws[:OUTPUTS] if OUTPUT_ORDER is not None else ws)
    print("%d samples: the inputs go to reals and back %s; the first outputs: %s"
          % (len(xs) // INPUTS, "unchanged" if not bad else "CHANGED in %d" % bad, ys[:min(4, len(ys))]))
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        if a[:1] == ["in"]:
            print(" ".join("%x" % word(n) for n in to_hardware([float(v) for v in a[1:]])))
        elif a[:1] == ["out"]:
            print(" ".join("%.10g" % v for v in from_hardware([int(w, 16) for w in a[1:]])))
        elif a[:1] == ["check"]:
            sys.exit(_check())
        else:
            print(__doc__)
    except ValueError as e:
        sys.exit("siena_io: %s" % e)
'''

H = '''/* The numbers of accelerator {name}, to its ports and back. Written by siena generate: do not edit.
 *
 *   {p}_to_hardware(x, n)       the real inputs of one sample -> the signed integers of the port
 *   {p}_word(n)                 a signed integer as the unsigned word of the port
 *   {p}_from_hardware(w)        a word read from the output port -> the real output
 *   {p}_outputs_from_hardware(w, y)   the words of one sample -> the real outputs
 *
 * Rounding is to the nearest, ties to even (llrint in the default rounding mode), as siena prepare
 * does. Link with -lm. */
#ifndef {P}_SIENA_IO_H
#define {P}_SIENA_IO_H

#include <math.h>
#include <stdint.h>

#define {P}_INPUTS           {n_in}
#define {P}_INPUT_BITS       {in_bits}
#define {P}_INPUT_FRACTION   {in_frac}
#define {P}_INPUT_PORT_BITS  {in_port}
#define {P}_OUTPUTS          {n_out}
#define {P}_OUTPUT_FRACTION  {out_frac}
#define {P}_OUTPUT_PORT_BITS {out_port}

{norm}{classes}{orders}
/* the real inputs of one sample ({P}_INPUTS values{x_note}) -> the signed integers to put on the port */
static inline void {p}_to_hardware(const double *x_in, int64_t *n)
{{
    const int64_t lo = -((int64_t)1 << ({P}_INPUT_BITS - 1));
    const int64_t hi = ((int64_t)1 << ({P}_INPUT_BITS - 1)) - 1;
    for (int k = 0; k < {P}_INPUTS; k++) {{
        double x = x_in[{x_index}];
        {normalize}
        int64_t v = (int64_t)llrint(ldexp(x, {P}_INPUT_FRACTION));
        n[k] = v < lo ? lo : v > hi ? hi : v;
    }}
}}

/* a signed integer as the unsigned word of the input port (two's complement) */
static inline uint64_t {p}_word(int64_t n)
{{
    return (uint64_t)n & ((((uint64_t)1) << {P}_INPUT_PORT_BITS) - 1);
}}

/* a word read from the output port -> the real output */
static inline double {p}_from_hardware(uint64_t w)
{{
    w &= (((uint64_t)1) << {P}_OUTPUT_PORT_BITS) - 1;
    int64_t v = (w >> ({P}_OUTPUT_PORT_BITS - 1)) ? (int64_t)w - ((int64_t)1 << {P}_OUTPUT_PORT_BITS) : (int64_t)w;
    return ldexp((double)v, -{P}_OUTPUT_FRACTION);
}}

/* the words of one sample read from the output port -> the real outputs{y_note} */
static inline void {p}_outputs_from_hardware(const uint64_t *w, double *y)
{{
    for (int k = 0; k < {P}_OUTPUTS; k++)
        y[{y_index}] = {p}_from_hardware(w[k]);
}}
{argmax}
#endif
'''

ARGMAX_C = '''
/* the index of the class with the largest output (a network that classifies) */
static inline int {p}_predicted_class(const double *y)
{{
    int best = 0;
    for (int k = 1; k < {P}_OUTPUTS; k++)
        if (y[k] > y[best]) best = k;
    return best;
}}
'''
