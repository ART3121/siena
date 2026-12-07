"""The steps of the siena command: generate, test and measure one target.

generate  writes the circuit of a configuration into its output folder, an
          AURORA project of its own, and siena.json there: what was asked
          and what was generated
test      simulates the output in AURORA and checks it against the reference
          model, bit for bit; the result goes to siena.json and report.md
measure   synthesizes the output with Yosys for Cyclone V; the area goes to
          siena.json and report.md

The output folder is overwritten by generate. To keep it from erasing
something else, generate only clears a folder that is empty or that holds an
AURORA project of the same name.
"""
import datetime
import json
import pathlib
import re
import shutil
import subprocess

from . import __version__
from . import dedicated, npu_compiler, sapho, sapho_npu, synthesis
from .config import NETWORK
from .paths import SienaError, aurora, arquivos_do_projeto, mostra, rel

MANIFEST = "siena.json"
REPORT = "report.md"

# how each testbench reports a pass, and the numbers in that line
PASSED = {
    "net_tb": (r"(\d+) samples, latency of (\d+) cycles, one sample every (\d+) cycles",
               ["samples", "latency", "interval"]),
    "npu_tb": (r"(\d+) networks on the same hardware", ["networks"]),
    "sapho_tb": (r"(\d+) samples, latency of (\d+) to (\d+) cycles, one sample every (\d+) to (\d+) cycles; "
                 r"(\d+) corner vectors, latency of (\d+) to (\d+) cycles",
                 ["samples", "latency_min", "latency", "interval_min", "interval", "corners",
                  "corner_latency_min", "corner_latency"]),
    "sapho_npu_tb": (r"(\d+) vectors and (\d+) corner, latency of (\d+) to (\d+) cycles \(delivery (\d+), "
                     r"network (\d+), return (\d+)\), one vector every (\d+) to (\d+) cycles",
                     ["samples", "corners", "latency_min", "latency", "delivery", "network", "return",
                      "interval_min", "interval"]),
}
NPU_NETWORK = r"network (\d+): (\d+) words loaded, (\d+) samples, (\d+) cycles per sample, (\d+) errors"


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def read_manifest(folder):
    p = pathlib.Path(folder) / MANIFEST
    if not p.exists():
        raise SienaError("%s was not generated: run `siena generate` first" % mostra(folder))
    return json.loads(p.read_text(encoding="utf-8"))


def write_manifest(folder, data):
    (pathlib.Path(folder) / MANIFEST).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")
    write_report(folder, data)


def clear_output(folder):
    """empties the output folder, if it is empty or one of ours"""
    folder = pathlib.Path(folder)
    if not folder.exists():
        return
    if any(folder.iterdir()) and not (folder / (folder.name + ".spf")).exists():
        raise SienaError("%s exists and is not a SIENA output: choose another output folder" % mostra(folder))
    shutil.rmtree(folder)


def generate(cfg):
    """writes the circuit of `cfg` and returns the manifest"""
    clear_output(cfg.output)
    cfg.output.parent.mkdir(parents=True, exist_ok=True)
    t = cfg.target
    if cfg.mode == "dedicated":
        layers = json.loads((cfg.network / NETWORK).read_text(encoding="utf-8"))["camadas"]
        form = t["form"]
        if form == "auto":
            form = "serial" if t["skip_zeros"] else \
                {"serie": "serial", "camadas": "layers"}[dedicated.escolhe_forma(layers, t["multipliers"])[0]]
        if form == "serial":
            _, npu, predicted = dedicated.gera_serie(cfg.network, t["multipliers"], cfg.samples, t["skip_zeros"],
                                                     saida=cfg.output)
            made = {"form": "serial", "macs": npu["NM"], "skip_zeros": t["skip_zeros"],
                    "predicted_latency": predicted}
        else:
            _, plan, layers = dedicated.gera(cfg.network, t["multipliers"], cfg.samples, saida=cfg.output)
            made = {"form": "layers", "plan": dedicated.descreve(plan),
                    "multipliers": sum(nm * npc for nm, npc in plan),
                    "predicted_latency": sum(dedicated.ciclos(c, f) for c, f in zip(layers, plan))}
        made.update(top="net_" + cfg.network.name, testbench="net_tb.v")
    elif cfg.mode == "family":
        networks = [cfg.network] + t["networks"]
        npu, _, _ = npu_compiler.compila(networks, cfg.samples, t["macs"], t["skip_zeros"], saida=cfg.output)
        made = {"macs": npu["NM"], "skip_zeros": t["skip_zeros"], "networks": [n.name for n in networks],
                "envelope": {k: npu[k] for k in ("XB", "WB", "AB", "AMAX", "WMAX", "BMAX", "LMAX")},
                "blocks": blocks(npu), "top": "npu", "testbench": "npu_tb.v"}
    elif cfg.mode == "sapho":
        g = sapho.gera(cfg.network, {"loop": "laco", "dirac": "dirac"}[t["program"]], t["word_bits"],
                       cfg.samples, saida=cfg.output)
        made = {"processor": g["nome"], "word_bits": t["word_bits"], "sums_need_bits": g["bits"],
                "top": g["nome"], "testbench": "sapho_tb.v"}
    else:
        g = sapho_npu.gera(cfg.network, t["macs"], t["word_bits"], cfg.samples, t["program"] == "unrolled",
                           saida=cfg.output)
        made = {"processor": g["proc"], "word_bits": g["bits"], "macs": g["npu"]["NM"],
                "predicted_npu_latency": g["previsto"], "top": g["nome"], "testbench": "sapho_npu_tb.v"}
    manifest = {"siena": __version__, "generated_at": now(), "config_file": cfg.file.as_posix(),
                "config": cfg.summary(), "generated": made}
    write_manifest(cfg.output, manifest)
    return manifest


def blocks(npu):
    """the optional NPU blocks the compiler put in"""
    return [b for b, has in (("conv1D window", npu["HAS_CONV"]), ("padding", npu.get("HAS_PAD")),
                             ("per-position bias", npu.get("HAS_POS_BIAS")),
                             ("variable shift", npu["FIXED_SHIFT"] < 0), ("ReLU", npu["HAS_RELU"]),
                             ("sparse form", npu["SPARSE"])) if has]


def stale(cfg, manifest):
    """True when the configuration changed since the output was generated"""
    return manifest["config"] != cfg.summary()


def test(folder):
    """simulates the output folder; returns the manifest with the result"""
    folder = pathlib.Path(folder)
    manifest = read_manifest(folder)
    made = manifest["generated"]
    tb = made["testbench"]
    args = ["aurora", "sim", tb, "--timeout", "1800"] + (["--fast"] if "processor" in made else [])
    try:
        r = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise SienaError("could not run aurora (%s): is AURORA installed and on the PATH?" % e) from None
    text = r.stdout + r.stderr
    name = tb[:-2]
    result = {"at": now(), "testbench": tb}
    m = re.search(r"%s: (PASSED|FAILED)(?:, )?([^\n]*)" % re.escape(name), text)
    if not m:
        result.update(status="ERROR", detail=text.strip().splitlines()[-20:])
    elif m.group(1) == "FAILED":
        result.update(status="FAIL", detail=[m.group(0)] + re.findall(r"ERROR in [^\n]*", text)[:10])
    else:
        pattern, keys = PASSED[name]
        n = re.search(pattern, m.group(2))
        result.update(status="PASS", line=m.group(0))
        if n:
            result.update(zip(keys, (int(v) for v in n.groups())))
        if name == "npu_tb":
            result["per_network"] = [dict(zip(["words_loaded", "samples", "cycles_per_sample", "errors"],
                                              (int(v) for v in g[1:])))
                                     for g in re.findall(NPU_NETWORK, text)]
    manifest["test"] = result
    write_manifest(folder, manifest)
    return manifest


def measure(folder):
    """synthesizes the output folder; returns the manifest with the area"""
    folder = pathlib.Path(folder)
    manifest = read_manifest(folder)
    made = manifest["generated"]
    if "processor" in made:
        proc = made["processor"]
        source = folder / proc / proc / (proc + ".v")
        if not source.exists():
            aurora(folder, "build")             # YANC compiles the processor
        if made["testbench"] == "sapho_tb.v":
            cells = synthesis.sintetiza(folder, [], proc, "sapho")
        else:
            for mif in source.parent.glob("*.mif"):
                shutil.copyfile(mif, folder / mif.name)
            files = [rel(source)] + [f for f in arquivos_do_projeto(folder) if f != rel(source)]
            cells = synthesis.sintetiza(folder, files, made["top"], "conjunto")
    else:
        cells = synthesis.sintetiza(folder, arquivos_do_projeto(folder), made["top"])
    counts = synthesis.resume(cells)
    result = {"at": now(), "tool": "Yosys synth_intel_alm, Cyclone V"}
    if isinstance(cells, str):
        result["error"] = cells
    else:
        result.update(zip(synthesis.CAMPOS, counts))
    manifest["measure"] = result
    write_manifest(folder, manifest)
    return manifest


def text(v):
    """a value as the report shows it"""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, list):
        return ", ".join(str(x) for x in v) or "none"
    return str(v)


def write_report(folder, m):
    """report.md: what was asked, what was generated, the test and the area"""
    c, g = m["config"], m["generated"]
    lines = ["# %s" % c["name"], "",
             "Written by siena %s from `%s`, generated %s." % (m["siena"], m["config_file"], m["generated_at"]), "",
             "| | |", "|---|---|",
             "| mode | %s |" % c["mode"],
             "| network | %s |" % pathlib.Path(c["network"]).name]
    lines += ["| %s | %s |" % (k.replace("_", " "), text(v)) for k, v in g.items()
              if k not in ("top", "testbench", "envelope", "networks") and v is not None]
    if "networks" in g:
        lines.append("| networks | %s |" % text(g["networks"]))
    if "envelope" in g:
        lines.append("| envelope | %s |" % ", ".join("%s %d" % kv for kv in g["envelope"].items()))
    lines.append("| top module | `%s` |" % g["top"])
    t = m.get("test")
    lines += ["", "## Test", ""]
    if not t:
        lines.append("Not run: `siena test`.")
    else:
        lines.append("**%s** (%s, %s)" % (t["status"], t["testbench"], t["at"]))
        if t["status"] == "PASS":
            lines += ["", "| | |", "|---|---|"]
            lines += ["| %s | %s |" % (k.replace("_", " "), v) for k, v in t.items()
                      if isinstance(v, int)]
            names = g.get("networks", [])
            for n, net in enumerate(t.get("per_network", [])):
                lines.append("| %s | %d samples, %d cycles per sample, %d errors |"
                             % (names[n] if n < len(names) else "network %d" % (n + 1), net["samples"],
                                net["cycles_per_sample"], net["errors"]))
        else:
            lines += ["", "```"] + t.get("detail", []) + ["```"]
    s = m.get("measure")
    lines += ["", "## Area", ""]
    if not s:
        lines.append("Not run: `siena measure`.")
    elif "error" in s:
        lines.append("Error: %s" % s["error"])
    else:
        lines += ["%s (%s). A synthesis estimate, without placement or routing." % (s["tool"], s["at"]), "",
                  "| LUTs | registers | multipliers | M10K | MLAB |", "|---|---|---|---|---|",
                  "| %d | %d | %d | %d | %d |" % tuple(s[k] for k in synthesis.CAMPOS)]
    (pathlib.Path(folder) / REPORT).write_text("\n".join(lines) + "\n", encoding="utf-8")
