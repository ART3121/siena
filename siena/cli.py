"""The siena command.

    siena start [FOLDER]               a screen that takes a trained model to a checked accelerator,
                                       asking along the way: prepare, explore, choose, run
    siena prepare NETWORK --model M --data D   a trained Keras model becomes the network in
                                       fixed point (rede_fixa.json) in folder NETWORK
    siena explore NETWORK [--test]     generate and measure the targets worth trying, side by side
    siena init NETWORK [--architecture A] [--file F]   write a commented siena.toml (or F) in a
                                       network folder; --pick N: target N of siena explore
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
        detail = "dataflow, handshake input: %s (%s), predicted latency %d cycles%s" % (
            count(g["multipliers"], "multiplier"), g["plan"], g["predicted_latency"],
            ", one sample every %d" % g["predicted_interval"] if "predicted_interval" in g else "")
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
    from . import explore
    # a file still as siena prepare or siena init wrote it is replaced; one that was edited needs --force
    written = [config.template(folder, arch, a.file) for arch in ("npu", "dataflow")] + explore.templates(folder, a.file)
    if target.exists() and not a.force and not config.untouched(target.read_text(encoding="utf-8"), written):
        raise SienaError("%s already exists and was changed (--force writes over it)" % mostra(target))
    if not (folder / config.NETWORK).exists():
        print("note: %s has no %s yet" % (folder, config.NETWORK))
    if a.pick is not None:
        row, fpga, stale = explore.picked(folder, a.pick)
        if a.architecture and a.architecture != row["architecture"]:
            raise SienaError("target %d is architecture %s, and --architecture says %s"
                             % (a.pick, row["architecture"], a.architecture))
        text = config.template(folder, row["architecture"], a.file, row["keys"], fpga, explore.note(a.pick, row))
        if stale:
            print("warning: %s changed after siena explore; run it again to compare the targets anew"
                  % config.NETWORK)
    else:
        text = config.template(folder, a.architecture or "npu", a.file)
    target.write_text(text, encoding="utf-8")
    print("written %s" % mostra(target))
    if a.pick is not None and explore.discard(folder):        # the choice is made: the table is enough
        print("removed the folders of the explored targets; the table stays in %s"
              % mostra(folder / "build" / explore.FOLDER / explore.TABLE))
    print("every key, what it takes and its default: docs/guide.md, \"Reference: siena.toml\"")
    print("  %s" % config.GUIDE)
    return 0


def cmd_prepare(a):
    from . import prepare
    folder = pathlib.Path(a.network)
    if (folder / config.NETWORK).exists() and not a.force:
        raise SienaError("%s already has %s (--force writes over it)" % (folder, config.NETWORK))
    classes = [c.strip() for c in a.classes.split(",")] if a.classes else None
    shape = prepare.parse_shape(a.shape) if a.shape else None
    prepare.prepare(folder, a.model, a.weights, a.data, fw=a.fw, fa=a.fa, word=a.word, task=a.task,
                    tolerance=a.tolerance, normalize=a.normalize, samples=a.samples, classes=classes, shape=shape)
    target = folder / config.FILE
    if not target.exists():
        target.write_text(config.template(folder, "npu", config.FILE), encoding="utf-8")
        print("written    %s: an NPU with the defaults, every key commented" % mostra(target))
    print("next       siena run %s" % mostra(folder))
    return 0


def load(a):
    return config.load(a.config, a.out)


def warn_stale(cfg):
    m = flow.read_manifest(cfg.output)
    if flow.stale(cfg, m):
        print("warning: %s changed after the output was generated; run `siena generate`" % mostra(cfg.file))


def show_connect(cfg, m):
    """where the user reads how to connect the accelerator"""
    helpers = m.get("interface", {}).get("helpers")
    print("connect    %s, section \"How to connect\"%s" % (
        mostra(cfg.output / flow.REPORT), "; %s convert the numbers" % " and ".join(helpers) if helpers else ""))


def cmd_generate(a):
    cfg = load(a)
    m = flow.generate(cfg, a.aurora)
    show_generated(m)
    print("output     %s%s" % (mostra(cfg.output), "  (AURORA project %s.spf)" % cfg.output.name if a.aurora else ""))
    show_connect(cfg, m)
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
    show_connect(cfg, m)
    return 1 if "error" in m["measure"] else 0


def cmd_explore(a):
    from . import explore
    explore.explore(a.network, test=a.test, jobs=a.jobs, samples=a.samples, fpga=a.fpga)
    return 0


def cmd_start(a):
    from . import start
    return start.start(a)


def cmd_tools(a):
    lines = tools.report()
    for tool, where in lines:
        print("%-10s %s" % (tool, where))
    missing = [t for t, where in lines if t in tools.NEEDED and where == "missing"]
    return 1 if a.check and missing else 0


def parser():
    p = argparse.ArgumentParser(prog="siena", formatter_class=argparse.RawDescriptionHelpFormatter,
                                description="SIENA: the hardware of a neural network in fixed point, generated,\n"
                                "checked bit for bit in simulation and measured.",
                                epilog="Each target is a siena.toml in the network folder; `siena init` writes one\n"
                                "with a comment on every key. Every key, what it takes and its default:\n"
                                "docs/guide.md, \"Reference: siena.toml\"\n  %s" % config.GUIDE)
    p.add_argument("--version", action="version", version="siena %s" % __version__)
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    s = sub.add_parser("start", help="a screen that takes a trained model to a checked accelerator, asking along "
                       "the way", description="Finds the trained model and its samples in FOLDER, and runs "
                       "prepare, explore, choose, generate, test and measure, with their progress on one screen; "
                       "what it cannot find or choose alone, it asks. Every answer can also come from the options: "
                       "with all of them, or out of a terminal, nothing is asked.")
    s.add_argument("folder", nargs="?", default=".", help="the network folder: where the model is, or where "
                   "rede_fixa.json is or goes (default: the current folder)")
    s.add_argument("--model", metavar="FILE", help="the trained model, as in siena prepare (default: the one in "
                   "FOLDER)")
    s.add_argument("--weights", metavar="FILE", help="its weights, for a Keras 2 or PyTorch model (default: the "
                   "one next to it)")
    s.add_argument("--data", metavar="FILE", help="samples of its input, as in siena prepare (default: the one "
                   "in FOLDER)")
    s.add_argument("--fpga", choices=list(config.FPGAS), help="the FPGA family (asked; out of a terminal, "
                   "cyclone_v)")
    s.add_argument("--prefer", choices=("balanced", "smallest", "fastest"), help="the target chosen first: "
                   "fewest LUTs times cycles, fewest LUTs, or fewest cycles (default: balanced)")
    s.add_argument("--fresh", action="store_true", help="explore again even when the last exploration holds")
    s.add_argument("--guide", action="store_true", help="show first what the folder needs (shown on its own the first "
                   "time, and when the folder has no model)")
    view = s.add_mutually_exclusive_group()
    view.add_argument("--plain", action="store_true", help="lines instead of the screen, and nothing asked")
    view.add_argument("--json", action="store_true", help="one JSON object per line (step, say, progress, end), "
                      "and nothing asked: for a program that shows the progress itself")
    s.set_defaults(run=cmd_start)

    s = sub.add_parser("prepare", help="a trained Keras or PyTorch model and samples of its input become the "
                       "network in fixed point", description="Reads a Keras model (without Keras: numpy and h5py "
                       "are enough) or a PyTorch model (with torch, running the file that defines it) and samples "
                       "of its input, chooses the fraction bits, and writes NETWORK/rede.json and "
                       "NETWORK/rede_fixa.json, with test samples; and NETWORK/siena.toml if there is none.")
    s.add_argument("network", help="the network folder to write (created if missing)")
    s.add_argument("--model", required=True, metavar="FILE",
                   help="the trained model: MODEL.keras (Keras 3); MODEL.json (Keras 2) with --weights; or "
                   "MODEL.py:NAME (PyTorch: the file that defines the network, and the class or call that builds "
                   "it) with --weights")
    s.add_argument("--weights", metavar="FILE",
                   help="the weights: the .h5 of a Keras 2 model, or the state_dict (.pt) of a PyTorch model")
    s.add_argument("--shape", metavar="SHAPE",
                   help="the shape of one sample of a PyTorch model, without the batch: 7, or 2x32 for 2 channels "
                   "by 32 positions (default: the shape of the samples of --data)")
    s.add_argument("--data", required=True, metavar="FILE",
                   help="input samples, as the model takes them: .npy, .npz (array X; and y, the class of each "
                   "sample, if any) or .csv (one sample per line)")
    s.add_argument("--fw", type=int, help="fraction bits of the weights (with --fa; default: chosen)")
    s.add_argument("--fa", type=int, help="fraction bits of the activations, the input included (default: chosen)")
    s.add_argument("--word", type=int, metavar="BITS",
                   help="the weights of every layer take BITS bits, each layer with its own fraction")
    s.add_argument("--task", choices=("classification", "regression"),
                   help="how the error is counted (default: from the model and the data)")
    s.add_argument("--tolerance", type=float, metavar="PERCENT",
                   help="the error accepted when choosing the fraction bits: classes that differ, or the mean "
                   "error over the spread of the outputs (default: 1)")
    s.add_argument("--normalize", action="store_true",
                   help="normalize each input over the data and fold the opposite into the first layer (dense)")
    s.add_argument("--samples", type=int, default=100, help="test samples, besides the 2 corners (default: 100)")
    s.add_argument("--classes", metavar="A,B,...", help="the names of the outputs of a classification")
    s.add_argument("--force", action="store_true", help="write over an existing rede_fixa.json")
    s.set_defaults(run=cmd_prepare)

    s = sub.add_parser("init", help="write a commented siena.toml in a network folder")
    s.add_argument("network", help="the network folder (with rede_fixa.json)")
    s.add_argument("--architecture", choices=config.ARCHITECTURES,
                   help="npu (one set of MACs runs every layer) or dataflow (hardware per layer); default: npu")
    s.add_argument("--pick", type=int, metavar="N", help="the keys of target N of the last `siena explore`")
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
    s = sub.add_parser("explore", help="generate and measure the targets worth trying for a network, side by side",
                       description="Generates the targets worth trying for a network (NPUs of 1, 2, 4... MACs, "
                       "with compressed weights, and the dataflow of a network of dense layers), synthesizes "
                       "them with Yosys, and shows a table of area and cycles; `siena init NETWORK --pick N` "
                       "writes the siena.toml of one of them.")
    s.add_argument("network", help="the network folder (with rede_fixa.json)")
    s.add_argument("--test", action="store_true", help="also simulate each target and measure its cycles")
    s.add_argument("--samples", type=int, default=10, help="test samples with --test (default: 10)")
    s.add_argument("--jobs", type=int, help="targets at a time (default: half the processors)")
    s.add_argument("--fpga", choices=list(config.FPGAS), default="cyclone_v", help="the FPGA family for Yosys")
    s.set_defaults(run=cmd_explore)

    s = sub.add_parser("tools", help="show where the simulators, Yosys and YANC were found")
    s.add_argument("--check", action="store_true", help="exit with 1 when Icarus Verilog or Yosys is missing "
                   "(what siena test and siena measure need)")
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
