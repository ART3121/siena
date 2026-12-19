"""The configuration of one target: siena.toml, next to the network it describes.

A network folder holds rede_fixa.json (the network in fixed point) and one or
more configuration files. siena.toml is the default one; another file, such
as stream.toml, describes another target for the same network.

The first choice is the architecture, the way the hardware runs the network:

  npu        one set of MACs runs every layer, one after the other, driven
             by one command per layer. Little area; the network can be
             loaded after synthesis (loadable = true); the input waits while
             a sample is computed.
  dataflow   one block of hardware per layer, the layers working at once on
             different samples. More area, more samples per second; the
             network is fixed at synthesis.

    name = "jet_tagger"            # optional: the output folder's name; default:
                                   # the network folder's name, then _STEM for a file other than
                                   # siena.toml (stream.toml: jet_tagger_stream)

    [target]
    architecture = "npu"           # npu | dataflow
    ...                            # the keys of the architecture, in KEYS

    [test]
    samples = 30                   # optional: test vectors (default: all of the network file)

    [measure]
    fpga = "cyclone_v"             # optional: cyclone_v | kintex_ultrascale

    [output]
    dir = "../../build/jet_tagger" # optional, relative to this file (default: build/NAME next to
                                   # this file)

Some keys apply only when another has a value (Key.when): networks only to a
loadable NPU, multipliers only to a handshake input. Giving one where it does
not apply is an error, not a silent no-op. load() reads and checks a file
and returns a Config; every error names the key and the values it takes.
"""
import dataclasses
import pathlib
import re
import tomllib

from .paths import SienaError

FILE = "siena.toml"
GUIDE = "https://github.com/ART3121/siena/blob/main/docs/guide.md#reference-sienatoml"
NETWORK = "rede_fixa.json"


def power_of_2(v):
    return v >= 1 and v & (v - 1) == 0


ARCHITECTURES = ("npu", "dataflow")

# the FPGA families siena measure knows, and the name Yosys gives them
FPGAS = {"cyclone_v": "cyclonev", "kintex_ultrascale": "xcu"}


@dataclasses.dataclass
class Key:
    kind: type
    default: object
    ok: object          # a check of the value, or None
    valid: str          # the values it takes, in words, for the error messages
    when: tuple = None  # (key, value): the key only applies when that other key has that value


# the keys of [target] for each architecture, after `architecture`
KEYS = {
    "npu": {
        "macs": Key(int, 1, lambda v: v >= 1, "an integer, 1 or more"),
        "loadable": Key(bool, False, None, "true or false"),
        "networks": Key(list, [], lambda v: all(isinstance(x, str) for x in v), "a list of network folders",
                        when=("loadable", True)),
        "skip_zeros": Key(bool, False, None, "true or false"),
        "block_depth": Key(int, 0, lambda v: v in (0, 512, 1024, 2048, 4096), "0, 512, 1024, 2048 or 4096",
                           when=("loadable", False)),
        "compress_weights": Key(bool, False, None, "true or false", when=("loadable", False)),
        "decode_bits": Key(int, 1, lambda v: v in (1, 2, 4, 8), "1, 2, 4 or 8", when=("compress_weights", True)),
        "host": Key(str, "none", lambda v: v in ("none", "sapho"), '"none" or "sapho"'),
        "sapho_program": Key(str, "loop", lambda v: v in ("loop", "unrolled"), '"loop" or "unrolled"',
                             when=("host", "sapho")),
        "sapho_word_bits": Key(int, None, lambda v: 2 <= v <= 32, "an integer up to 32", when=("host", "sapho")),
    },
    "dataflow": {
        "input": Key(str, "handshake", lambda v: v in ("handshake", "stream"), '"handshake" or "stream"'),
        "multipliers": Key(int, None, lambda v: v >= 1, "an integer, 1 or more", when=("input", "handshake")),
        "clock_mhz": Key(int, 40, lambda v: v >= 1, "an integer, the FPGA clock in MHz", when=("input", "stream")),
        "rate_mhz": Key(int, 40, lambda v: v >= 1, "an integer, the sample rate in MHz",
                        when=("input", "stream")),
        "multiply": Key(str, "dsp", lambda v: v in ("dsp", "lut"), '"dsp" or "lut"', when=("input", "stream")),
    },
}
MEASURE = {
    "fpga": Key(str, "cyclone_v", lambda v: v in FPGAS, " or ".join('"%s"' % f for f in FPGAS)),
}
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


@dataclasses.dataclass
class Config:
    file: pathlib.Path          # the siena.toml
    network: pathlib.Path       # the network folder (where rede_fixa.json is)
    name: str
    architecture: str
    target: dict                # the keys of the architecture that apply, defaults filled
    samples: int | None
    fpga: str
    output: pathlib.Path

    def summary(self):
        """what the configuration asks, as plain data (stored with the output, to tell if it changed)"""
        target = {k: ([p.as_posix() for p in v] if k == "networks" else v) for k, v in self.target.items()}
        return {"name": self.name, "architecture": self.architecture, "target": target,
                "samples": self.samples, "fpga": self.fpga, "network": self.network.as_posix()}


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


def _value(where, key, spec, table):
    """the value of a key, checked, or its default"""
    if key not in table:
        return spec.default
    v = table[key]
    # bool is an int in Python: an integer key must not take true or false
    right = isinstance(v, spec.kind) and not (spec.kind is int and isinstance(v, bool))
    if not right or (spec.ok and not spec.ok(v)):
        raise SienaError("%s.%s = %s: it takes %s" % (where, key, toml(v), spec.valid))
    return v


def _target(table):
    """the architecture and its keys, checked"""
    arch = table.get("architecture")
    if "mode" in table:
        raise SienaError("target.mode is from an older siena: the first key is now architecture = %s "
                         "(docs/guide.md, section 4)" % " | ".join('"%s"' % a for a in ARCHITECTURES))
    if arch is None:
        raise SienaError("[target] needs architecture = %s" % " | ".join('"%s"' % a for a in ARCHITECTURES))
    if arch not in ARCHITECTURES:
        raise SienaError("target.architecture = %s: it takes %s"
                         % (toml(arch), " or ".join('"%s"' % a for a in ARCHITECTURES)))
    spec = KEYS[arch]
    hint = {("npu", "multipliers"): "an NPU is sized by macs",
            ("dataflow", "macs"): "a dataflow accelerator is sized by multipliers (handshake input) or by "
                                  "clock_mhz and rate_mhz (stream input)"}
    for (where, key), text in hint.items():
        if arch == where and key in table:
            raise SienaError("target.%s does not apply to architecture %s: %s" % (key, toml(arch), text))
    _only("[target] of architecture %s" % toml(arch), table, ["architecture"] + list(spec))
    values = {}
    for key, k in spec.items():
        if k.when:
            other, wanted = k.when
            if values.get(other) != wanted:            # absent: that key did not apply either
                if key in table:
                    raise SienaError("target.%s only applies when %s = %s, and here %s = %s"
                                     % (key, other, toml(wanted), other, toml(values.get(other, spec[other].default))))
                continue
        values[key] = _value("target", key, k, table)
    return arch, values


def load(path=None, output=None):
    """reads and checks a configuration; `output` overrides [output] dir"""
    file = find(path)
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SienaError("%s: %s" % (file, e)) from None
    _only(file.name, data, ["name", "target", "test", "measure", "output"])
    network = file.parent
    if not (network / NETWORK).exists():
        raise SienaError("%s has no %s: put the configuration next to the network in fixed point"
                         % (network, NETWORK))

    name = data.get("name", network.name if file.stem == "siena" else "%s_%s" % (network.name, file.stem))
    if not isinstance(name, str) or not NAME.match(name):
        raise SienaError("name = %s is not valid: letters, digits and _, starting with a letter, up to 64"
                         % toml(name))

    target = data.get("target")
    if not isinstance(target, dict):
        raise SienaError("%s needs a [target] table, with architecture = %s"
                         % (file.name, " | ".join('"%s"' % a for a in ARCHITECTURES)))
    arch, values = _target(target)
    if arch == "npu":
        if values["host"] == "sapho" and values["loadable"]:
            raise SienaError("an NPU on a SAPHO processor (host = \"sapho\") has its network fixed in memory: "
                             "loadable = true is not implemented there")
        if values["host"] == "sapho" and values["skip_zeros"]:
            raise SienaError("skip_zeros is not implemented for an NPU on a SAPHO processor (host = \"sapho\")")
        if values.get("compress_weights") and (values["macs"] != 1 or values["skip_zeros"]):
            raise SienaError("compress_weights needs macs = 1 and skip_zeros = false: the decoder gives one "
                             "weight at a time, in the order of the memory")
        if values["loadable"]:
            others = []
            for n in values["networks"]:
                p = (network / n).resolve()
                if not (p / NETWORK).exists():
                    raise SienaError("target.networks: %s has no %s" % (n, NETWORK))
                others.append(p)
            values["networks"] = others
    elif values["input"] == "stream" and values["clock_mhz"] % values["rate_mhz"]:
        raise SienaError("target.clock_mhz = %d is not a multiple of target.rate_mhz = %d: the accelerator takes "
                         "one sample every clock_mhz / rate_mhz cycles" % (values["clock_mhz"], values["rate_mhz"]))

    test = data.get("test", {})
    _only("[test]", test, ["samples"])
    samples = test.get("samples")
    if samples is not None and (not isinstance(samples, int) or isinstance(samples, bool) or samples < 1):
        raise SienaError("test.samples = %s: it takes an integer, 1 or more" % toml(samples))

    measure = data.get("measure", {})
    _only("[measure]", measure, list(MEASURE))
    fpga = _value("measure", "fpga", MEASURE["fpga"], measure)

    out = data.get("output", {})
    _only("[output]", out, ["dir"])
    if output:
        folder = pathlib.Path(output).resolve()
    elif "dir" in out:
        folder = (file.parent / out["dir"]).resolve()
    else:
        folder = (file.parent / "build" / name).resolve()
    if not NAME.match(folder.name):
        raise SienaError("the output folder's name must have only letters, digits and _: %s"
                         % folder)
    return Config(file, network.resolve(), name, arch, values, samples, fpga, folder)


# the lines of a new configuration: (code, comment); the comments line up. A line that starts with
# "# " is a key left at its default, or one that applies only with another key's value
HEAD = [
    ("# name = \"{name}\"", "the output folder's name (this is the default)"),
    ("", None),
    ("[target]", None),
    ("architecture = \"{architecture}\"", "npu (one set of MACs runs every layer) | dataflow (hardware per layer)"),
]
LINES = {
    "npu": [("macs = 1", "MACs in parallel; rounded down to a power of 2 the network can use"),
            ("loadable = false", "true: a load port, and the NPU runs other networks without a new synthesis"),
            ("# networks = []", "loadable: the other networks it must run, e.g. [\"../jet_mlp_b\"]"),
            ("skip_zeros = false", "skip the zero weights (1 MAC, no conv1D)"),
            ("# block_depth = 0", "fixed network: words in each bank of the weight memory: 0 (the depth that "
                                  "takes the fewest M10K) | 512 | 1024 | 2048 | 4096"),
            ("# compress_weights = false", "fixed network, 1 MAC: weights Rice-coded without loss, decoded in "
                                           "hardware: less memory, more cycles"),
            ("# decode_bits = 1", "compress_weights: bits the decoder reads per cycle: 1 | 2 | 4 | 8 (more "
                                  "logic, fewer cycles)"),
            ("host = \"none\"", "none | sapho (the NPU on the link of a SAPHO processor)"),
            ("# sapho_program = \"loop\"", "host = \"sapho\": loop | unrolled (one line per word)"),
            ("# sapho_word_bits = 13", "host = \"sapho\": the processor word; default: the activation width")],
    "dataflow": [("input = \"handshake\"", "handshake (valid/ready: the input waits) | stream (one sample every "
                                              "K cycles, never waits)"),
                 ("# multipliers = 16", "handshake: multipliers of the whole accelerator; default: one per layer"),
                 ("# clock_mhz = 40", "stream: the FPGA clock, a multiple of rate_mhz"),
                 ("# rate_mhz = 40", "stream: the sample rate (40 at the LHC); K = clock_mhz / rate_mhz"),
                 ("# multiply = \"dsp\"", "stream: dsp (DSP blocks) | lut (logic)")],
}
TAIL = [
    ("", None),
    ("[test]", None),
    ("# samples = 30", "test vectors; default: all of rede_fixa.json"),
    ("", None),
    ("# [measure]", None),
    ("# fpga = \"cyclone_v\"", "cyclone_v | kintex_ultrascale (for siena measure)"),
    ("", None),
    ("# [output]", None),
    ("# dir = \"../../build/{name}\"", "relative to this file; default: build/{name} next to this file"),
]


def untouched(text, templates):
    """True when a configuration is still one of these templates, as siena wrote it. The first line is
    left out: it says how to run the folder, as the command that wrote it was given the folder (t2, ./t2
    or ., from where it ran), and so it differs for the same file"""
    rest = text.split("\n", 1)[-1]
    return any(rest == t.split("\n", 1)[-1] for t in templates)


def template(network, architecture, file=FILE, values=None, fpga=None, note=None):
    """the text of a new configuration `file` for the network folder `network`; `values` sets keys of
    [target] (the others stay at their defaults, commented when the template comments them), `fpga`
    the FPGA of [measure], `note` a line on where the choice came from"""
    network = pathlib.Path(network)
    folder = network.resolve().name
    stem = pathlib.Path(file).stem
    name = folder if stem == "siena" else "%s_%s" % (folder, stem)
    where = network.as_posix() if file == FILE else (network / file).as_posix()
    values = dict(values or {})
    if fpga and fpga != MEASURE["fpga"].default:
        values["fpga"] = fpga
        values["[measure]"] = True
    lines = ["# SIENA configuration of network %s.  Run:  siena run %s" % (folder, where),
             "# The network in fixed point is rede_fixa.json, in this folder.",
             "# Every key, what it takes and its default: docs/guide.md, \"Reference: siena.toml\"",
             "#   %s" % GUIDE, ""]
    if note:
        lines[-1:-1] = ["# " + note]
    for code, comment in HEAD + LINES[architecture] + TAIL:
        code = code.format(name=name, architecture=architecture)
        key = code.lstrip("# ").split(" = ")[0]
        if key in values:
            code = key if key.startswith("[") else "%s = %s" % (key, toml(values[key]))
        lines.append(code if comment is None else "%s# %s" % (code.ljust(max(32, len(code) + 2)), comment.format(name=name)))
    return "\n".join(lines) + "\n"
