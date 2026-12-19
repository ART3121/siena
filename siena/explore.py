"""siena explore: the targets worth trying for one network, generated and measured side by side.

    siena explore NETWORK [--test] [--jobs N] [--samples N]

NETWORK is a network folder (with rede_fixa.json). The targets tried:

  npu, macs = 1, 2, 4, ...      up to the most MACs the network can use (npu_compiler.macs_uteis)
  npu, compress_weights         1 MAC, the weights Rice-coded, decode_bits = 1 and 8
  npu, skip_zeros               1 MAC, when a fifth of the weights or more are zero and there is no
                                conv1D
  dataflow, handshake input     multipliers = L, 4L, 16L and 64L (L layers), only for a network of
                                dense layers, and only while it has that many products

Left out: the NPU on a SAPHO processor (it needs YANC, and its cycles are the program's), the
loadable NPU (it is chosen for what it runs, not for its size) and the dataflow with a stream
input (sized by the clock and the sample rate, which only the user knows).

Each target is generated into NETWORK/build/explore/TARGET and synthesized with Yosys, a few at a
time; with --test, also simulated (with --samples test samples, 10 by default) and its cycles
measured. The table, explore.md, and the data, explore.json, go to NETWORK/build/explore. A target
is marked * when no other uses at most as many LUTs, multipliers and memory blocks and at most as
many cycles per sample, and less of one of them: the choice is among the marked ones.

`siena init NETWORK --pick N` writes the siena.toml of target N of the table. Once a target is
chosen, there or in siena start, the folders of the targets are removed (discard): the choice and
every later one need only explore.json, and the target chosen is generated anew in its own folder.
"""
import concurrent.futures
import hashlib
import json
import os
import pathlib
import shutil
import time

from . import config, flow, npu_compiler, synthesis
from .config import FILE, NETWORK, Config
from .paths import SienaError, mostra

FOLDER = "explore"
RESULT = "explore.json"
TABLE = "explore.md"
SAMPLES = 10


def digest(network):
    return hashlib.sha256((pathlib.Path(network) / NETWORK).read_bytes()).hexdigest()[:16]


def zero_share(layers):
    total = zeros = 0
    for c in layers:
        for row in c["pesos"]:
            total += len(row)
            zeros += sum(1 for w in row if w == 0)
    return zeros / total if total else 0.0


def candidates(network):
    """the targets to try: (name, architecture, keys of [target])"""
    layers = flow.read_layers(network)
    conv = any(npu_compiler.posicoes(c) > 1 for c in layers)
    out = []
    m, top = 1, npu_compiler.macs_uteis(layers, 1 << 20)
    while m <= top:
        out.append(("npu_m%d" % m, "npu", {"macs": m}))
        m *= 2
    for d in (1, 8):
        out.append(("npu_rice_d%d" % d, "npu", {"compress_weights": True, "decode_bits": d}))
    if not conv and zero_share(layers) >= 0.2:
        out.append(("npu_zeros", "npu", {"skip_zeros": True}))
    if not conv:
        n = len(layers)
        products = sum(c["entradas"] * c["saidas"] for c in layers)
        for k in (n, 4 * n, 16 * n, 64 * n):
            if k <= products:
                out.append(("handshake_%d" % k, "dataflow", {"input": "handshake", "multipliers": k}))
    return out


def target_config(network, name, architecture, keys, folder, samples, fpga):
    """the Config of one target, as config.load would give it for a siena.toml with these keys"""
    arch, values = config._target(dict(architecture=architecture, **keys))
    return Config(network / FILE, network, "%s_%s" % (network.name, name), arch, values, samples, fpga, folder)


def run_one(network, name, architecture, keys, folder, samples, fpga, test):
    """generate, test (optional) and measure one target; returns its row"""
    row = {"target": name, "architecture": architecture, "keys": keys, "folder": folder.as_posix()}
    start = time.monotonic()
    try:
        cfg = target_config(network, name, architecture, keys, folder, samples, fpga)
        m = flow.generate(cfg, False)
        made = m["generated"]
        row["detail"] = made.get("plan") or ("%d MACs" % made["macs"] if made["architecture"] == "npu" else "")
        row["predicted_cycles"] = made.get("predicted_interval") or made.get("predicted_latency")
        if test:
            m = flow.test(folder)
            t = m["test"]
            row["test"] = t["status"]
            row["latency"] = t.get("latency")
            row["interval"] = t.get("interval")
            if t["status"] != "PASS":
                row["error"] = "test %s" % t["status"]
                return row
        m = flow.measure(folder)
        s = m["measure"]
        if "error" in s:
            row["error"] = s["error"]
        else:
            row["area"] = {k: s[k] for k in synthesis.FIELDS[s.get("fpga", "cyclonev")]}
    except SienaError as e:
        row["error"] = str(e)
    row["seconds"] = round(time.monotonic() - start, 1)
    return row


def cycles(row):
    """the cycles between two samples: measured when tested, otherwise the generator's prediction"""
    return row.get("interval") or row.get("latency") or row.get("predicted_cycles")


def compared(fpga):
    """the resources a target is compared by: all but the registers, which every logic block has"""
    return [f for f in synthesis.FIELDS[fpga] if f != "registers"]


def front(rows, fields):
    """marks the rows no other row beats: at most as large in every field and as slow, smaller in one"""
    ok = [r for r in rows if "area" in r]
    for r in ok:
        mine = [r["area"][f] for f in fields] + [cycles(r)]
        r["front"] = not any(
            all(a <= b for a, b in zip(theirs, mine)) and any(a < b for a, b in zip(theirs, mine))
            for o in ok if o is not r for theirs in [[o["area"][f] for f in fields] + [cycles(o)]])


def explore(network, test=False, jobs=None, samples=SAMPLES, fpga="cyclone_v", say=print, progress=None):
    """generates and measures the targets of a network; progress(done, total), if given, after each one"""
    network = pathlib.Path(network).resolve()
    if not (network / NETWORK).exists():
        raise SienaError("%s has no %s: give a network folder" % (network, NETWORK))
    base = network / "build" / FOLDER
    todo = candidates(network)
    jobs = jobs or max(1, min(len(todo), (os.cpu_count() or 2) // 2))
    fpga_key = config.FPGAS[fpga]
    tool = synthesis.TITLES[fpga_key][0]
    say("explore    %s: %d targets, generated%s and synthesized (%s), %d at a time"
        % (network.name, len(todo), ", simulated" if test else "", tool.split(", ")[1], jobs))
    rows = []
    if progress:
        progress(0, len(todo))
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        work = [pool.submit(run_one, network, n, a, k, base / n, samples, fpga, test) for n, a, k in todo]
        try:
            for f in concurrent.futures.as_completed(work):
                r = f.result()
                rows.append(r)
                if progress:
                    progress(len(rows), len(todo))
                say("           %-16s %s" % (r["target"], ("error: " + r["error"]) if "error" in r else
                                           "done in %.0f s" % r["seconds"]))
        except BaseException:
            # Ctrl+C: the targets not started yet are dropped (the ones running got the signal too)
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    order = {n: i for i, (n, _, _) in enumerate(todo)}
    rows.sort(key=lambda r: order[r["target"]])
    front(rows, compared(fpga_key))
    data = {"network": network.as_posix(), "rede_fixa": digest(network), "fpga": fpga, "tool": tool,
            "tested": test, "rows": rows, "fields": synthesis.FIELDS[fpga_key]}
    base.mkdir(parents=True, exist_ok=True)
    (base / RESULT).write_text(json.dumps(data, indent=1), encoding="utf-8")
    lines = table(data)
    (base / TABLE).write_text("# Targets of %s\n\n" % network.name + "\n".join(lines) + "\n", encoding="utf-8")
    say("")
    for line in lines:
        say(line)
    say("")
    say("table      %s" % mostra(base / TABLE))
    say("next       siena init %s --pick N   (the siena.toml of target N)" % mostra(network))
    return data


def table(data):
    """the table of explore.md (and of the terminal)"""
    fpga = config.FPGAS[data["fpga"]]
    titles = synthesis.TITLES[fpga][1]
    head = ["#", "target", "keys"] + titles + ["cycles per sample", ""]
    body = []
    for i, r in enumerate(data["rows"], 1):
        keys = ", ".join("%s = %s" % (k, config.toml(v)) for k, v in r["keys"].items())
        if "error" in r:
            body.append([str(i), r["target"], keys] + [""] * len(titles) + [r["error"], ""])
            continue
        c = cycles(r)
        measured = "interval" in r or "latency" in r
        body.append([str(i), r["target"], keys] + [str(r["area"][f]) for f in data["fields"]] +
                    ["%d%s" % (c, "" if measured else " (predicted)"), "*" if r.get("front") else ""])
    widths = [max(len(x) for x in col) for col in zip(head, *body)]
    lines = ["| " + " | ".join(h.ljust(w) for h, w in zip(head, widths)) + " |",
             "|" + "|".join("-" * (w + 2) for w in widths) + "|"]
    lines += ["| " + " | ".join(x.ljust(w) for x, w in zip(row, widths)) + " |" for row in body]
    lines += ["", "Area from %s; cycles %s. * : no other target uses at most as many %s and at most as many "
              "cycles, with fewer of one of them." % (
                  data["tool"], "measured by siena test, which every target with cycles passed bit for bit"
                  if data["tested"] else
                  "predicted by the generator (siena explore --test measures them)",
                  words(t for f, t in zip(data["fields"], titles) if f in compared(fpga)))]
    return lines


def words(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def note(n, row):
    """the first comment of the siena.toml of target n"""
    return "Target %d (%s) of siena explore." % (n, row["target"])


def templates(network, file):
    """the siena.toml that siena init --pick would write, for every target of the last explore"""
    f = pathlib.Path(network) / "build" / FOLDER / RESULT
    if not f.exists():
        return []
    data = json.loads(f.read_text(encoding="utf-8"))
    return [config.template(network, row["architecture"], file, row["keys"], data["fpga"], note(n, row))
            for n, row in enumerate(data["rows"], 1) if "error" not in row]


def discard(network):
    """removes the folders of the explored targets, once one is chosen; explore.json and explore.md stay.
    Only a folder named after a target of explore.json and marked by its siena.json goes. Returns how
    many went"""
    base = pathlib.Path(network) / "build" / FOLDER
    f = base / RESULT
    if not f.exists():
        return 0
    gone = 0
    for row in json.loads(f.read_text(encoding="utf-8"))["rows"]:
        d = base / row["target"]
        if d.is_dir() and (d / flow.MANIFEST).exists():
            shutil.rmtree(d)
            gone += 1
    return gone


def picked(network, n):
    """the architecture and keys of target n of the last explore of the network"""
    network = pathlib.Path(network)
    f = network / "build" / FOLDER / RESULT
    if not f.exists():
        raise SienaError("%s has not been explored: run `siena explore %s` first" % (network, network))
    data = json.loads(f.read_text(encoding="utf-8"))
    if not 1 <= n <= len(data["rows"]):
        raise SienaError("--pick takes a number from 1 to %d, the first column of %s"
                         % (len(data["rows"]), mostra(f.parent / TABLE)))
    row = data["rows"][n - 1]
    if "error" in row:
        raise SienaError("target %d (%s) failed in the exploration: %s" % (n, row["target"], row["error"]))
    stale = data["rede_fixa"] != digest(network)
    return row, data["fpga"], stale
