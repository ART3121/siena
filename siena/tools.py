"""Where the external tools are: Icarus Verilog, Verilator, Yosys and YANC.

SIENA does not need AURORA. It needs the tools below, and looks for each one
in this order:

1. a folder given in the environment: SIENA_OSS_CAD (an OSS CAD Suite, or any
   folder with a bin/ holding iverilog, vvp, verilator, yosys, yosys-abc) and
   SIENA_YANC (a YANC package: bin/ with cmmcomp and asmcomp, and SAPHO/);
2. the PATH;
3. the OSS CAD Suite that install.sh downloads, in ~/.local/share/siena/
   oss-cad-suite ($XDG_DATA_HOME/siena/ when that is set; on Windows, the
   folder siena in %LOCALAPPDATA%);
4. the AURORA bundle, if AURORA is installed: it carries the same tools.

| tool        | needed by                                  |
|-------------|--------------------------------------------|
| iverilog    | siena test (every architecture)            |
| vvp         | siena test (every architecture)            |
| verilator   | siena test; optional, faster               |
| yosys       | siena measure                              |
| yosys-abc   | siena measure                              |
| YANC        | an NPU with host = "sapho" (test, measure) |

The AURORA bundle is not laid out the same on every system. On Linux and
macOS every tool is in oss-cad-suite/bin. On Windows only Yosys is there:
Icarus Verilog and Verilator come from MSYS2, in msys/ucrt64/bin, with the
compiler Verilator uses (g++) next to them and make and sh in msys/usr/bin.
In an MSYS2 tree Verilator is verilator_bin.exe (the name `verilator` is a
Perl script, which Windows does not run as a program), and it needs what the
script would give it: VERILATOR_ROOT, and the Python of the same tree for the
makefile of the model. environment() and verilator_flags() give both.
"""
import json
import os
import pathlib
import shutil
import subprocess

from .paths import SienaError

WINDOWS = os.name == "nt"
EXE = ".exe" if WINDOWS else ""
# the folders of the AURORA bundle that hold the tools, in the order they are searched
BUNDLE_BINS = ("oss-cad-suite/bin", "msys/ucrt64/bin")
# the other name a tool has: on Windows, Verilator is verilator_bin.exe
OTHER_NAMES = {"verilator": ("verilator_bin",)} if WINDOWS else {}
HINT = {
    "iverilog": "Icarus Verilog",
    "vvp": "Icarus Verilog",
    "verilator": "Verilator",
    "yosys": "Yosys",
    "yosys-abc": "Yosys (yosys-abc comes with it)",
}


def own_oss_cad():
    """the folder where install.sh puts the OSS CAD Suite (it may not exist)"""
    if WINDOWS and os.environ.get("LOCALAPPDATA"):
        data = pathlib.Path(os.environ["LOCALAPPDATA"])
    else:
        data = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")
    return data / "siena" / "oss-cad-suite"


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
    roots = [pathlib.Path.home() / ".local/share/aurora/toolchain"]
    if os.environ.get("LOCALAPPDATA"):
        local = pathlib.Path(os.environ["LOCALAPPDATA"])
        roots += [local / "Programs/AURORA/toolchain", local / "aurora/toolchain"]
    for root in roots:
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
    # with the extension, so that on Windows the PATH search does not return a script of the same name
    names = [n + EXE for n in (tool,) + OTHER_NAMES.get(tool, ())]
    env = os.environ.get("SIENA_OSS_CAD")
    places = [pathlib.Path(env) / "bin" / n for n in names] if env else []
    for n in names:
        on_path = shutil.which(n)
        if on_path:
            places.append(pathlib.Path(on_path))
    places += [own_oss_cad() / "bin" / n for n in names]
    b = bundle()
    if b:
        places += [b / folder / n for folder in BUNDLE_BINS for n in names]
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


def make_path(path):
    """a path as make takes it: with forward slashes and, on Windows, by its short (8.3) name when it
    has a space or a character outside ASCII, because make splits a path at a space"""
    text = str(path)
    if WINDOWS and (" " in text or not text.isascii()):
        try:
            import ctypes
            short = ctypes.create_unicode_buffer(1024)
            if 0 < ctypes.windll.kernel32.GetShortPathNameW(text, short, 1024) < 1024:
                text = short.value
        except (OSError, AttributeError):
            pass
    return text.replace("\\", "/")


def _msys_verilator(tool_path):
    """True for the Verilator of an MSYS2 tree, as in the AURORA bundle on Windows"""
    return pathlib.Path(tool_path).stem == "verilator_bin"


def environment(tool_path):
    """the environment to run a tool in. On Windows the OSS CAD Suite binaries need their lib/ on the
    PATH, and the ones of an MSYS2 tree the make and sh of its usr/bin, which Verilator runs to
    compile the model. Verilator called as verilator_bin also needs VERILATOR_ROOT"""
    b = pathlib.Path(tool_path).parent
    folders = [b, b.parent / "lib"]
    if WINDOWS and (b.parent.parent / "usr" / "bin" / "make.exe").is_file():
        folders.append(b.parent.parent / "usr" / "bin")
    env = dict(os.environ, PATH=os.pathsep.join([str(f) for f in folders] + [os.environ.get("PATH", "")]))
    if _msys_verilator(tool_path):
        root = b.parent / "share" / "verilator"
        if root.is_dir():
            env["VERILATOR_ROOT"] = make_path(root)
        env["LC_ALL"] = "C"
    return env


def verilator_flags(tool_path):
    """what Verilator needs on its command line here, besides the flags of the simulation. In an MSYS2
    tree: the Python of the tree for the makefile of the model, which would call a python3 Windows
    does not have, and no compiler cache"""
    if not _msys_verilator(tool_path):
        return []
    flags = ["-MAKEFLAGS", "OBJCACHE="]
    python = pathlib.Path(tool_path).parent / ("python" + EXE)
    if python.is_file():
        flags += ["-MAKEFLAGS", "PYTHON3=" + make_path(python)]
    return flags


# what siena test and siena measure cannot do without; Verilator and YANC are for some targets only
NEEDED = ("iverilog", "vvp", "yosys", "yosys-abc")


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
