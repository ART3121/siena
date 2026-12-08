"""The configuration of one target: siena.toml, next to the network it describes.

A network folder holds rede_fixa.json (the network in fixed point) and one or
more configuration files. siena.toml is the default one; another file, such
as stream.toml, describes another target for the same network.

    name = "jet_tagger"            # optional: the output folder's name; default:
                                   # the network folder's name, then _STEM for a file other than
                                   # siena.toml (stream.toml: jet_tagger_stream)

    [target]
    mode = "dedicated"             # dedicated | family | sapho | sapho_npu | stream
    ...                            # the keys of the mode, below

    [test]
    samples = 30                   # optional: test vectors (default: all of the network file)

    [output]
    dir = "../../build/jet_tagger" # optional, relative to this file (default: build/NAME in the
                                   # current folder)

load() reads and checks a file and returns a Config; every error names the
key and the values it takes.
"""
import dataclasses
import pathlib
import re
import tomllib

from .paths import SienaError

FILE = "siena.toml"
NETWORK = "rede_fixa.json"


def power_of_2(v):
    return v >= 1 and v & (v - 1) == 0


# the FPGA families siena measure knows, and the name Yosys gives them
FPGAS = {"cyclone_v": "cyclonev", "kintex_ultrascale": "xcu"}

# for each mode: key -> (type, default, check, the valid values in words)
MODES = {
    "dedicated": {
        "multipliers": (int, 1, lambda v: v >= 1, "an integer, 1 or more"),
        "form": (str, "auto", lambda v: v in ("auto", "layers", "serial"), '"auto", "layers" or "serial"'),
        "skip_zeros": (bool, False, None, "true or false"),
    },
    "family": {
        "macs": (int, 1, power_of_2, "a power of 2"),
        "networks": (list, [], lambda v: all(isinstance(x, str) for x in v), "a list of network folders"),
        "skip_zeros": (bool, False, None, "true or false"),
    },
    "sapho": {
        "program": (str, "loop", lambda v: v in ("loop", "dirac"), '"loop" or "dirac"'),
        "word_bits": (int, 32, lambda v: 2 <= v <= 32, "an integer from 2 to 32"),
    },
    "sapho_npu": {
        "macs": (int, 1, lambda v: v >= 1, "an integer, 1 or more (rounded down to a power of 2)"),
        "program": (str, "loop", lambda v: v in ("loop", "unrolled"), '"loop" or "unrolled"'),
        "word_bits": (int, None, lambda v: 2 <= v <= 32, "an integer up to 32 (default: the activation width)"),
    },
    "stream": {
        "clock_mhz": (int, 40, lambda v: v >= 1, "an integer, the FPGA clock in MHz"),
        "rate_mhz": (int, 40, lambda v: v >= 1, "an integer, the sample rate in MHz (40 at the LHC)"),
        "multiply": (str, "dsp", lambda v: v in ("dsp", "lut"), '"dsp" or "lut"'),
        "fpga": (str, "kintex_ultrascale", lambda v: v in FPGAS, " or ".join('"%s"' % f for f in FPGAS)),
    },
}
PLANNED = {}
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


@dataclasses.dataclass
class Config:
    file: pathlib.Path          # the siena.toml
    network: pathlib.Path       # the network folder (where rede_fixa.json is)
    name: str
    mode: str
    target: dict                # the keys of the mode, defaults filled
    samples: int | None
    output: pathlib.Path

    def summary(self):
        """what the configuration asks, as plain data (stored with the output, to tell if it changed)"""
        target = {k: ([p.as_posix() for p in v] if k == "networks" else v) for k, v in self.target.items()}
        return {"name": self.name, "mode": self.mode, "target": target, "samples": self.samples,
                "network": self.network.as_posix()}


def find(path=None):
    """the configuration file of a path: the file itself, or siena.toml inside a folder"""
    p = pathlib.Path(path or ".")
    if p.is_dir():
        if not (p / FILE).exists():
            raise SienaError("%s has no %s; `siena init %s` writes one" % (p, FILE, p))
        p = p / FILE
    if not p.exists():
        raise SienaError("%s is neither a configuration file nor a network folder" % p)
    return p.resolve()


def toml(v):
    """a value written as in TOML, for the error messages"""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"%s"' % v
    if isinstance(v, list):
        return "[%s]" % ", ".join(toml(x) for x in v)
    return str(v)


def _only(where, table, keys):
    extra = sorted(set(table) - set(keys))
    if extra:
        raise SienaError("%s: unknown key%s %s; the valid ones are %s"
                         % (where, "s" if len(extra) > 1 else "", ", ".join(extra), ", ".join(keys)))


def load(path=None, output=None):
    """reads and checks a configuration; `output` overrides [output] dir"""
    file = find(path)
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SienaError("%s: %s" % (file, e)) from None
    _only(file.name, data, ["name", "target", "test", "output"])
    network = file.parent
    if not (network / NETWORK).exists():
        raise SienaError("%s has no %s: put the configuration next to the network in fixed point"
                         % (network, NETWORK))

    name = data.get("name", network.name if file.stem == "siena" else "%s_%s" % (network.name, file.stem))
    if not isinstance(name, str) or not NAME.match(name):
        raise SienaError("name = %s is not valid: letters, digits and _, starting with a letter, up to 64"
                         % toml(name))

    target = data.get("target")
    if not isinstance(target, dict) or "mode" not in target:
        raise SienaError("%s needs a [target] table with a mode: %s" % (file.name, " | ".join(MODES)))
    mode = target["mode"]
    if mode in PLANNED:
        raise SienaError("target.mode = %s: %s" % (toml(mode), PLANNED[mode]))
    if mode not in MODES:
        raise SienaError("target.mode = %s is not a mode; the modes are %s" % (toml(mode), " | ".join(MODES)))
    spec = MODES[mode]
    _only("[target] of mode %s" % mode, target, ["mode"] + list(spec))
    values = {}
    for key, (kind, default, ok, valid) in spec.items():
        v = target.get(key, default)
        if key in target:
            # bool is an int in Python: an integer key must not take true or false
            right = isinstance(v, kind) and not (kind is int and isinstance(v, bool))
            if not right or (ok and not ok(v)):
                raise SienaError("target.%s = %s: it takes %s" % (key, toml(v), valid))
        values[key] = v
    if mode == "dedicated" and values["skip_zeros"] and values["form"] == "layers":
        raise SienaError('target.skip_zeros = true needs form = "serial" (or "auto")')
    if mode == "stream" and values["clock_mhz"] % values["rate_mhz"]:
        raise SienaError("target.clock_mhz = %d is not a multiple of target.rate_mhz = %d: the circuit takes "
                         "one sample every clock_mhz / rate_mhz cycles" % (values["clock_mhz"], values["rate_mhz"]))
    if mode == "family":
        others = []
        for n in values["networks"]:
            p = (network / n).resolve()
            if not (p / NETWORK).exists():
                raise SienaError("target.networks: %s has no %s" % (n, NETWORK))
            others.append(p)
        values["networks"] = others

    test = data.get("test", {})
    _only("[test]", test, ["samples"])
    samples = test.get("samples")
    if samples is not None and (not isinstance(samples, int) or isinstance(samples, bool) or samples < 1):
        raise SienaError("test.samples = %s: it takes an integer, 1 or more" % toml(samples))

    out = data.get("output", {})
    _only("[output]", out, ["dir"])
    if output:
        folder = pathlib.Path(output).resolve()
    elif "dir" in out:
        folder = (file.parent / out["dir"]).resolve()
    else:
        folder = (pathlib.Path.cwd() / "build" / name).resolve()
    if not NAME.match(folder.name):
        raise SienaError("the output folder's name must have only letters, digits and _: %s"
                         % folder)
    return Config(file, network.resolve(), name, mode, values, samples, folder)


# the lines of a new configuration: (code, comment); the comments line up
HEAD = [
    ("# name = \"{name}\"", "the output folder's name (this is the default)"),
    ("", None),
    ("[target]", None),
    ("mode = \"{mode}\"", "dedicated | family | sapho | sapho_npu | stream"),
]
KEYS = {
    "dedicated": [("multipliers = 1", "multipliers of the whole circuit (the knob)"),
                  ("form = \"auto\"", "auto (the lower latency) | layers | serial"),
                  ("skip_zeros = false", "serial form with 1 multiplier: skip the zero weights")],
    "family": [("macs = 1", "NPU MACs, a power of 2"),
               ("networks = []", "other network folders the same NPU runs, e.g. [\"../jet_mlp_b\"]"),
               ("skip_zeros = false", "1 MAC and no conv1D: skip the zero weights")],
    "sapho": [("program = \"loop\"", "loop | dirac (the C± Dirac notation, unrolled by YANC)"),
              ("word_bits = 32", "the processor word, 2 to 32")],
    "sapho_npu": [("macs = 1", "MACs of the NPU on the link"),
                  ("program = \"loop\"", "loop | unrolled (one toma_sync / cade_sync line per word)"),
                  ("# word_bits = 13", "the processor word; default: the NPU activation width")],
    "stream": [("clock_mhz = 40", "the FPGA clock; a multiple of rate_mhz"),
               ("rate_mhz = 40", "one sample per bunch crossing; clock / rate cycles per sample"),
               ("multiply = \"dsp\"", "dsp (DSP blocks) | lut (logic)"),
               ("fpga = \"kintex_ultrascale\"", "kintex_ultrascale | cyclone_v (for siena measure)")],
}
TAIL = [
    ("", None),
    ("[test]", None),
    ("# samples = 30", "test vectors; default: all of rede_fixa.json"),
    ("", None),
    ("# [output]", None),
    ("# dir = \"../../build/{name}\"", "relative to this file; default: build/{name} in the current folder"),
]


def template(network, mode, file=FILE, values=None):
    """the text of a new configuration `file` for the network folder `network`; `values` replaces the
    default of some keys of the mode"""
    network = pathlib.Path(network)
    folder = network.resolve().name
    stem = pathlib.Path(file).stem
    name = folder if stem == "siena" else "%s_%s" % (folder, stem)
    keys = []
    for code, comment in KEYS[mode]:
        key = code.lstrip("# ").split(" = ")[0]
        if values and key in values:
            code = "%s = %s" % (key, values[key])
        keys.append((code, comment))
    where = network.as_posix() if file == FILE else (network / file).as_posix()
    lines = ["# SIENA configuration of network %s.  Run:  siena run %s" % (folder, where),
             "# The network in fixed point is rede_fixa.json, in this folder.", ""]
    for code, comment in HEAD + keys + TAIL:
        code = code.format(name=name, mode=mode)
        lines.append(code if comment is None else "%s# %s" % (code.ljust(max(32, len(code) + 2)), comment.format(name=name)))
    return "\n".join(lines) + "\n"
