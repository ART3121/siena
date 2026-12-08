"""Simulation of a generated folder, with Icarus Verilog or Verilator, and
compilation of its SAPHO processors with YANC. No AURORA.

What to simulate comes from the folder's siena.json ("project"): the sources
in order, the testbench, and the SAPHO processors, if any. Everything runs
in the folder itself, because the testbenches and the processors read their
memory files ($readmemh, $readmemb) relative to it. The build files go to
.siena/ in the folder.

SAPHO processors: YANC writes, for each processor NAME, the folder
NAME/NAME/ with the processor (NAME.v) and its memories. The memories are
copied to the folder root, where processor.v looks for them, and the
library of the processor (processor.v, core.v, ula.v...) is YANC's SAPHO/.

Engines:

icarus     iverilog and vvp; the default for the accelerators without a
           processor, and the one that writes a waveform (wave=True)
verilator  for an NPU on a SAPHO processor and for a stream dataflow, when
           Verilator is installed: the C± program runs thousands of cycles
           per sample, and a stream dataflow has thousands of multipliers
           working every cycle; Verilator is many times faster than Icarus
           on both
"""
import pathlib
import shutil
import subprocess

from . import tools
from .paths import SienaError, mostra, projeto

BUILD = ".siena"
TIMEOUT = 1800          # seconds per simulation
VERILATOR_FLAGS = ["--binary", "--main", "-j", "0", "-Wno-fatal", "-Wno-TIMESCALEMOD", "-Wno-DECLFILENAME",
                   "-Wno-STMTDLY", "--timing", "--x-assign", "fast", "--relative-includes"]


def run(args, cwd, what, timeout=TIMEOUT, check=True, tool=None):
    """runs a tool and returns its output; stops with the end of the output when it fails (check).
    tool: the tool whose environment the program needs, when the program is not the tool itself (a
    model compiled by Verilator runs with the libraries of the compiler that made it)"""
    try:
        r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=tools.environment(tool or args[0]), timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SienaError("%s took more than %d s, in %s" % (what, timeout, mostra(cwd))) from None
    except OSError as e:
        raise SienaError("could not run %s (%s)" % (what, e)) from None
    text = r.stdout + r.stderr
    if check and r.returncode:
        tail = "\n".join(text.strip().splitlines()[-20:])
        raise SienaError("%s failed, in %s:\n%s" % (what, mostra(cwd), tail))
    return text


def processor_source(folder, name):
    """the Verilog YANC writes for processor NAME, relative to the folder"""
    return "%s/%s/%s.v" % (name, name, name)


def build_processors(folder, force=False):
    """compiles each SAPHO processor of the folder with YANC (cmmcomp, then asmcomp) and copies its
    memories to the folder root; returns the processor sources, relative to the folder"""
    folder = pathlib.Path(folder)
    names = projeto(folder)["processors"]
    if not names:
        return []
    bin_ = tools.yanc() / "bin"
    sources = []
    for name in names:
        src = folder / name
        out = src / name
        made = out / (name + ".v")
        # again when the program or a file it reads (weights, inputs) is newer than the processor
        if force or not made.exists() or any(f.stat().st_mtime > made.stat().st_mtime
                                              for f in src.iterdir() if f.is_file()):
            run([bin_ / ("cmmcomp" + tools.EXE), name + ".cmm", "-o", name, "--lang=en"], src,
                "cmmcomp (YANC) on %s.cmm" % name)
            run([bin_ / ("asmcomp" + tools.EXE), "%s/%s.asm" % (name, name), "-f", "100", "-c", "2000",
                 "--lang=en"], src, "asmcomp (YANC) on %s.asm" % name)
        for f in list(out.glob("*.mif")) + list(out.glob("pc_*_mem.txt")):
            shutil.copyfile(f, folder / f.name)
        sources.append(processor_source(folder, name))
    return sources


def engine_for(folder, wave=False):
    """icarus or verilator, as the module text says"""
    p = projeto(folder)
    big = p["processors"] or p["testbench"] == "stream_tb.v"
    if big and not wave and tools.find("verilator", required=False):
        return "verilator"
    return "icarus"


def simulate(folder, wave=False):
    """simulates the folder's testbench; returns (engine, output). The testbench's own verdict
    (PASSED or FAILED) is in the output: reading it is the caller's job"""
    folder = pathlib.Path(folder).resolve()
    p = projeto(folder)
    tb = p["testbench"]
    if not tb:
        raise SienaError("%s has no testbench in its siena.json" % mostra(folder))
    top = pathlib.Path(tb).stem
    files = build_processors(folder) + list(p["sources"]) + [tb]
    library = ["-y", tools.yanc() / "SAPHO"] if p["processors"] else []
    build = folder / BUILD
    build.mkdir(exist_ok=True)
    engine = engine_for(folder, wave)
    if engine == "verilator":
        verilator = tools.find("verilator")
        # the folder of the model relative to this one: Verilator hands it to make as it is written
        obj = BUILD + "/verilator"
        run([verilator] + VERILATOR_FLAGS + tools.verilator_flags(verilator)
            + ["-I" + str(folder), "--top-module", top, "-Mdir", obj] + library + files,
            folder, "verilator (compiling %s)" % tb)
        return engine, run([folder / obj / ("V" + top + tools.EXE)], folder, "the simulation of %s" % tb,
                           check=False, tool=verilator)
    vvp_file = build / (top + ".vvp")
    run([tools.find("iverilog"), "-grelative-include", "-I", folder, "-s", top, "-o", vvp_file] + library + files,
        folder, "iverilog (compiling %s)" % tb)
    return engine, run([tools.find("vvp"), "-n", vvp_file] + (["-fst"] if wave else ["+nowave"]), folder,
                       "the simulation of %s" % tb, check=False)
