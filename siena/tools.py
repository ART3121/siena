"""Where the external tools are: Icarus Verilog, Verilator, Yosys and YANC.

SIENA does not need AURORA. It needs the tools below, and looks for each one
in this order:

1. a folder given in the environment: SIENA_OSS_CAD (an OSS CAD Suite, or any
   folder with a bin/ holding iverilog, vvp, verilator, yosys, yosys-abc) and
   SIENA_YANC (a YANC package: bin/ with cmmcomp and asmcomp, and SAPHO/);
2. the PATH;
3. the AURORA bundle, if AURORA is installed: it carries the same tools.

| tool        | needed by                                  |
|-------------|--------------------------------------------|
| iverilog    | siena test (every architecture)            |
| vvp         | siena test (every architecture)            |
| verilator   | siena test; optional, faster               |
| yosys       | siena measure                              |
| yosys-abc   | siena measure                              |
| YANC        | an NPU with host = "sapho" (test, measure) |
"""
import json
import os
import pathlib
import shutil
import subprocess

from .paths import SienaError

EXE = ".exe" if os.name == "nt" else ""
HINT = {
    "iverilog": "Icarus Verilog",
    "vvp": "Icarus Verilog",
    "verilator": "Verilator",
    "yosys": "Yosys",
    "yosys-abc": "Yosys (yosys-abc comes with it)",
}


def _bundle():
    """the AURORA bundle folder, if AURORA is installed; None otherwise"""
    if shutil.which("aurora"):
        try:
            r = subprocess.run(["aurora", "tools", "--json"], capture_output=True, encoding="utf-8", timeout=60)
            root = pathlib.Path(json.loads(r.stdout)["root"])
            if root.is_dir():
                return root
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            pass
    for root in (pathlib.Path.home() / ".local/share/aurora/toolchain",
                 pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "aurora/toolchain"):
        if root.is_dir() and (root / "oss-cad-suite").is_dir():
            return root
    return None


_BUNDLE = []


def bundle():
    if not _BUNDLE:
        _BUNDLE.append(_bundle())
    return _BUNDLE[0]


def find(tool, required=True):
    """the path of an executable, or None when it is optional and missing"""
    env = os.environ.get("SIENA_OSS_CAD")
    places = [pathlib.Path(env) / "bin" / (tool + EXE)] if env else []
    on_path = shutil.which(tool)
    if on_path:
        places.append(pathlib.Path(on_path))
    b = bundle()
    if b:
        places.append(b / "oss-cad-suite" / "bin" / (tool + EXE))
    for p in places:
        if p.is_file():
            return p
    if required:
        raise SienaError("%s not found: install %s (the OSS CAD Suite has it) and put it on the PATH, or set "
                         "SIENA_OSS_CAD to the folder that has bin/%s" % (tool, HINT.get(tool, tool), tool))
    return None


def yanc():
    """the YANC folder: bin/cmmcomp, bin/asmcomp and SAPHO/"""
    places = []
    if os.environ.get("SIENA_YANC"):
        places.append(pathlib.Path(os.environ["SIENA_YANC"]))
    on_path = shutil.which("cmmcomp")
    if on_path:
        places.append(pathlib.Path(on_path).resolve().parent.parent)
    b = bundle()
    if b:
        places.append(b / "yanc")
    for p in places:
        if (p / "bin" / ("cmmcomp" + EXE)).is_file() and (p / "SAPHO" / "processor.v").is_file():
            return p
    raise SienaError("YANC not found: an NPU with host = \"sapho\" needs it. Install YANC (github.com/nipscernlab/yanc) and set "
                     "SIENA_YANC to its folder (the one with bin/ and SAPHO/)")


def environment(tool_path):
    """the environment to run a tool in: on Windows the OSS CAD Suite binaries need their lib/ on the PATH"""
    b = pathlib.Path(tool_path).parent
    return dict(os.environ, PATH=os.pathsep.join([str(b), str(b.parent / "lib"), os.environ.get("PATH", "")]))


def report():
    """each tool, where it was found, or that it is missing: for `siena tools`"""
    lines = []
    for tool in ("iverilog", "vvp", "verilator", "yosys", "yosys-abc"):
        p = find(tool, required=False)
        lines.append((tool, str(p) if p else "missing"))
    try:
        lines.append(("YANC", str(yanc())))
    except SienaError:
        lines.append(("YANC", "missing (only an NPU with host = \"sapho\" needs it)"))
    a = shutil.which("aurora")
    lines.append(("aurora", (a + " (optional: siena generate --aurora)") if a else "not installed (optional)"))
    return lines
