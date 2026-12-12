"""The siena command.

    siena init NETWORK [--architecture A] [--file F]   write a commented siena.toml (or F) in a
                                       network folder
    siena generate [CONFIG] [--aurora] write the accelerator into the output folder
    siena test [CONFIG] [--wave]       simulate it, bit for bit against the reference model
    siena measure [CONFIG]             synthesize it with Yosys (Cyclone V, or the FPGA of [measure])
    siena run [CONFIG]                 generate, test and measure
    siena tools                        where the simulators, Yosys and YANC were found

CONFIG is a siena.toml or a network folder that has one (default: the
current folder). Every command takes --out DIR to write somewhere else than
the configuration says. AURORA is optional: --aurora also writes the output
as an AURORA project, to open it in the IDE.
"""
import argparse
import pathlib
import sys

from . import __version__, config, flow, synthesis, tools
from .paths import SienaError, mostra


def count(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def rice_text(g):
    r = g.get("compressed_weights")
    if not r:
        return ""
    return ", weights Rice-coded (%s bits per weight, %d words of %d bits), decoded %s per cycle" % (
        r["bits_per_weight"], r["words"], r["word_bits"], count(r["decode_bits"], "bit"))


def show_generated(m):
    g = m["generated"]
    c = m["config"]
    if g["architecture"] == "npu":
        if g.get("host") == "sapho":
            detail = "NPU with the network fixed in memory, %s%s, on link 0 of SAPHO processor %s (%d-bit word)" % (
                count(g["macs"], "MAC"), rice_text(g), g["processor"], g["word_bits"])
        elif g["loadable"]:
            detail = "NPU with a load port, %s, sized for %s; blocks: %s" % (
                count(g["macs"], "MAC"), ", ".join(g["networks"]), ", ".join(g["blocks"]) or "none")
        else:
            detail = "NPU with the network fixed in memory, %s%s%s, predicted latency %d cycles" % (
                count(g["macs"], "MAC"), ", skipping zero weights" if g["skip_zeros"] else "",
                rice_text(g), g["predicted_latency"])
    elif g["input"] == "stream":
        detail = ("dataflow, stream input: one sample every %d cycles at %d MHz, %s (%s), products in %s; "
                  "predicted latency %d cycles (%s ns)" % (
                      g["interval"], c["target"]["clock_mhz"], count(g["multipliers"], "multiplier"), g["plan"],
                      "DSP" if g["multiply"] == "dsp" else "logic", g["predicted_latency"], g["latency_ns"]))
    else:
        detail = "dataflow, handshake input: %s (%s), predicted latency %d cycles" % (
            count(g["multipliers"], "multiplier"), g["plan"], g["predicted_latency"])
    print("generated  %s: %s" % (c["name"], detail))


def show_test(m):
    t = m["test"]
    if t["status"] == "PASS":
        keys = [("samples", lambda v: count(v, "sample")), ("networks", lambda v: count(v, "network")),
                ("latency", lambda v: "latency %d cycles" % v), ("interval", lambda v: "one every %d cycles" % v)]
        print("test       PASS: " + ", ".join(f(t[k]) for k, f in keys if k in t) + " (%s)" % t["simulator"])
        names = m["generated"].get("networks", [])
        for name, net in zip(names, t.get("per_network", [])):
            print("           %s: %d samples, %d cycles per sample" % (name, net["samples"], net["cycles_per_sample"]))
    else:
        print("test       %s" % t["status"])
        for line in t.get("detail", []):
            print("           " + line)


def show_measure(m):
    s = m["measure"]
    if "error" in s:
        print("measure    error: %s" % s["error"])
    else:
        fpga = s.get("fpga", "cyclonev")
        tool, titles = synthesis.TITLES[fpga]
        words = ["%s %s" % (s[k], t[:-1] if s[k] == 1 and t in ("LUTs", "registers", "multipliers") else t)
                 for k, t in zip(synthesis.FIELDS[fpga], titles)]
        print("measure    %s (Yosys, %s)" % (", ".join(words), tool.split(", ")[1]))


def cmd_init(a):
    folder = pathlib.Path(a.network)
    if not folder.is_dir():
        raise SienaError("%s is not a folder" % folder)
    if not a.file.endswith(".toml") or "/" in a.file:
        raise SienaError("--file takes a file name ending in .toml, such as stream.toml")
    target = folder / a.file
    if target.exists() and not a.force:
        raise SienaError("%s already exists (--force writes over it)" % target)
    if not (folder / config.NETWORK).exists():
        print("note: %s has no %s yet" % (folder, config.NETWORK))
    target.write_text(config.template(folder, a.architecture, a.file), encoding="utf-8")
    print("written %s" % target)
    print("every key, what it takes and its default: docs/guide.md, \"Reference: siena.toml\"")
    print("  %s" % config.GUIDE)
    return 0


def load(a):
    return config.load(a.config, a.out)


def warn_stale(cfg):
    m = flow.read_manifest(cfg.output)
    if flow.stale(cfg, m):
        print("warning: %s changed after the output was generated; run `siena generate`" % mostra(cfg.file))


def cmd_generate(a):
    cfg = load(a)
    m = flow.generate(cfg, a.aurora)
    show_generated(m)
    print("output     %s%s" % (mostra(cfg.output), "  (AURORA project %s.spf)" % cfg.output.name if a.aurora else ""))
    return 0


def show_wave(folder, m):
    fst = pathlib.Path(folder) / (m["test"]["testbench"][:-2] + ".fst")
    if fst.exists():
        print("wave       %s" % mostra(fst))
    else:
        print("wave       none: this testbench does not write a waveform")


def cmd_test(a):
    cfg = load(a)
    warn_stale(cfg)
    m = flow.test(cfg.output, a.wave)
    show_test(m)
    if a.wave:
        show_wave(cfg.output, m)
    return 0 if m["test"]["status"] == "PASS" else 1


def cmd_measure(a):
    cfg = load(a)
    warn_stale(cfg)
    m = flow.measure(cfg.output)
    show_measure(m)
    return 1 if "error" in m["measure"] else 0


def cmd_run(a):
    cfg = load(a)
    show_generated(flow.generate(cfg, a.aurora))
    m = flow.test(cfg.output, a.wave)
    show_test(m)
    if a.wave:
        show_wave(cfg.output, m)
    if m["test"]["status"] != "PASS":
        print("report     %s" % mostra(cfg.output / flow.REPORT))
        return 1
    m = flow.measure(cfg.output)
    show_measure(m)
    print("report     %s" % mostra(cfg.output / flow.REPORT))
    return 1 if "error" in m["measure"] else 0


def cmd_tools(a):
    for tool, where in tools.report():
        print("%-10s %s" % (tool, where))
    return 0


def parser():
    p = argparse.ArgumentParser(prog="siena", formatter_class=argparse.RawDescriptionHelpFormatter,
                                description="SIENA: the hardware of a neural network in fixed point, generated,\n"
                                "checked bit for bit in simulation and measured.",
                                epilog="Each target is a siena.toml in the network folder; `siena init` writes one\n"
                                "with a comment on every key. Every key, what it takes and its default:\n"
                                "docs/guide.md, \"Reference: siena.toml\"\n  %s" % config.GUIDE)
    p.add_argument("--version", action="version", version="siena %s" % __version__)
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    s = sub.add_parser("init", help="write a commented siena.toml in a network folder")
    s.add_argument("network", help="the network folder (with rede_fixa.json)")
    s.add_argument("--architecture", choices=config.ARCHITECTURES, default="npu",
                   help="npu (one set of MACs runs every layer) or dataflow (hardware per layer); default: npu")
    s.add_argument("--file", default=config.FILE, help="the file name, for another target of the same network "
                   "(default: siena.toml)")
    s.add_argument("--force", action="store_true", help="write over an existing file")
    s.set_defaults(run=cmd_init)

    for name, run, text in (("generate", cmd_generate, "write the accelerator into the output folder"),
                            ("test", cmd_test, "simulate the output, bit for bit against the reference model"),
                            ("measure", cmd_measure, "synthesize the output with Yosys (the FPGA of [measure])"),
                            ("run", cmd_run, "generate, test and measure")):
        s = sub.add_parser(name, help=text)
        s.add_argument("config", nargs="?", default=".",
                       help="a siena.toml, or a network folder with one (default: the current folder)")
        s.add_argument("--out", metavar="DIR", help="the output folder (default: the configuration's)")
        if name in ("generate", "run"):
            s.add_argument("--aurora", action="store_true", help="also write the output as an AURORA project "
                           "(NAME.spf), to open it in the IDE; needs AURORA")
        if name in ("test", "run"):
            s.add_argument("--wave", action="store_true", help="also write the waveform (TESTBENCH.fst), "
                           "with Icarus")
        s.set_defaults(run=run)
    s = sub.add_parser("tools", help="show where the simulators, Yosys and YANC were found")
    s.set_defaults(run=cmd_tools)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        return a.run(a)
    except SienaError as e:
        print("siena: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
