"""Synthesis for Cyclone V with the Yosys of the AURORA bundle: the area of a generated circuit.

The count is what Yosys reports after mapping (synth_intel_alm, family
cyclonev): LUTs (ALUT cells, adder cells included), registers, multipliers
(DSP blocks), M10K memory blocks and memories in LUTs (MLAB). It is a
synthesis estimate, not a Quartus result: there is no placement, routing or
maximum frequency, and Quartus may count the same Verilog differently. It
serves to compare circuits with each other.

Yosys is called directly, not through `aurora synth`, because it looks for
ABC in a bundle folder where it is not; here the synth_intel_alm script
stops before LUT mapping and the last steps are repeated with the path of
ABC (abc9 -exe).

The SAPHO processor.v skips the $readmemb of its two memories when the macro
YOSYS exists, and Yosys always defines it: with empty memories it removes the
whole processor and the count is zero. So a SAPHO synthesis uses a temporary
copy of processor.v without those two guards (the bundle is not changed),
reads the modules with -defer, for the $readmemb to take each processor's
file names, and runs where the .mif files are.
"""
import json
import os
import pathlib
import subprocess
import tempfile


def bundle():
    """the AURORA bundle folder: the one `aurora tools` reports, or the Linux default"""
    try:
        r = subprocess.run(["aurora", "tools", "--json"], capture_output=True, encoding="utf-8", timeout=60)
        return pathlib.Path(json.loads(r.stdout)["root"])
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return pathlib.Path.home() / ".local/share/aurora/toolchain"


BUNDLE = bundle()
BIN = BUNDLE / "oss-cad-suite/bin"
SAPHO = BUNDLE / "yanc/SAPHO"
EXE = ".exe" if os.name == "nt" else ""
# on Windows the bundle's yosys.exe needs the libraries of oss-cad-suite/lib
AMBIENTE = dict(os.environ, PATH=os.pathsep.join([str(BIN), str(BIN.parent / "lib"), os.environ.get("PATH", "")]))
GUARDA = "`ifdef YOSYS\n\t// Yosys ignores this\n`else\n\tinitial $readmemb(FNAME, mem);\n`endif\n"
LIMITE = 1800       # seconds per circuit

FIM = ("techmap -map +/intel_alm/common/abc9_map.v; abc9 -exe {abc} -maxlut 6 -W 600; "
       "techmap -map +/intel_alm/common/abc9_unmap.v; techmap -map +/intel_alm/common/alm_map.v; "
       "opt -fast; clean; hierarchy -check; tee -q -o {json} stat -json")

CAMPOS = ["luts", "registers", "multipliers", "m10k", "mlab"]


def sintetiza(onde, arquivos, topo, parametros=None):
    """the cell count by type, or the error as text. `arquivos` are relative to the folder `onde`.
    parametros "sapho": the processor `topo` alone, in its folder onde/topo/topo; "conjunto": a
    processor that comes in `arquivos`, with what is connected to it"""
    onde = pathlib.Path(onde)
    with tempfile.TemporaryDirectory() as tmp:
        saida = pathlib.Path(tmp) / "stat.json"
        ler = "read_verilog"
        if parametros in ("sapho", "conjunto"):
            fonte = (SAPHO / "processor.v").read_text(encoding="utf-8")
            if fonte.count(GUARDA) != 2:
                return "the bundle's processor.v changed: the $readmemb guards are not where they were"
            copia = pathlib.Path(tmp) / "processor.v"
            copia.write_text(fonte.replace(GUARDA, "\tinitial $readmemb(FNAME, mem);\n"), encoding="utf-8")
            nucleo = [copia] + [SAPHO / f for f in ("core.v", "ula.v", "addr_dec.v", "instr_dec.v")]
            if parametros == "sapho":
                arquivos, onde = nucleo + [topo + ".v"], onde / topo / topo
            else:
                arquivos = nucleo + list(arquivos)
            ler = "read_verilog -defer"
        # forward slashes, which the Yosys script takes on any system
        roteiro = "%s %s; " % (ler, " ".join(pathlib.Path(a).as_posix() for a in arquivos))
        roteiro += "synth_intel_alm -family cyclonev -top %s -noiopad -noclkbuf -run :map_luts; " % topo
        roteiro += FIM.format(abc=(BIN / ("yosys-abc" + EXE)).as_posix(), json=saida.as_posix())
        try:
            r = subprocess.run([str(BIN / ("yosys" + EXE)), "-q", "-p", roteiro], cwd=onde, capture_output=True,
                               encoding="utf-8", errors="replace", env=AMBIENTE, timeout=LIMITE)
        except subprocess.TimeoutExpired:
            return "took more than %d s" % LIMITE
        except OSError as e:
            return "could not run Yosys (%s): is the AURORA bundle installed?" % e
        if r.returncode or not saida.exists():
            linhas = (r.stdout + r.stderr).strip().splitlines()
            return linhas[-1][:200] if linhas else "Yosys stopped with code %d and no message" % r.returncode
        d = json.load(open(saida, encoding="utf-8"))
        return d["design"]["num_cells_by_type"]


def resume(celulas):
    """LUTs, registers, multipliers, M10K and MLAB from a cell count, or the error"""
    if isinstance(celulas, str):
        return ["error: " + celulas] + [""] * 4
    soma = lambda prefixo: sum(n for t, n in celulas.items() if t.startswith(prefixo))  # noqa: E731
    return [soma("MISTRAL_ALUT"), soma("MISTRAL_FF"), soma("MISTRAL_MUL"), soma("MISTRAL_M10K"), soma("MISTRAL_MLAB")]
