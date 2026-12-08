"""Synthesis for Cyclone V with Yosys: the area of a generated circuit.

The count is what Yosys reports after mapping (synth_intel_alm, family
cyclonev): LUTs (ALUT cells, adder cells included), registers, multipliers
(DSP blocks), M10K memory blocks and memories in LUTs (MLAB). It is a
synthesis estimate, not a Quartus result: there is no placement, routing or
maximum frequency, and Quartus may count the same Verilog differently. It
serves to compare circuits with each other.

Yosys and yosys-abc are found by tools.py (SIENA_OSS_CAD, the PATH, or the
AURORA bundle). The synth_intel_alm script stops before LUT mapping and the
last steps are repeated with the path of ABC (abc9 -exe), so that the ABC
found next to Yosys is the one used.

The SAPHO processor.v skips the $readmemb of its two memories when the macro
YOSYS exists, and Yosys always defines it: with empty memories it removes the
whole processor and the count is zero. So a SAPHO synthesis uses a temporary
copy of processor.v without those two guards (YANC is not changed), reads
the modules with -defer, for the $readmemb to take each processor's file
names, and runs where the .mif files are.
"""
import json
import pathlib
import subprocess
import tempfile

from . import tools
from .paths import SienaError

GUARDA = "`ifdef YOSYS\n\t// Yosys ignores this\n`else\n\tinitial $readmemb(FNAME, mem);\n`endif\n"
LIMITE = 1800       # seconds per circuit

FIM = ("techmap -map +/intel_alm/common/abc9_map.v; abc9 -exe {abc} -maxlut 6 -W 600; "
       "techmap -map +/intel_alm/common/abc9_unmap.v; techmap -map +/intel_alm/common/alm_map.v; "
       "opt -fast; clean; hierarchy -check; tee -q -o {json} stat -json")

CAMPOS = ["luts", "registers", "multipliers", "m10k", "mlab"]
# what is counted for each FPGA family (the Yosys name), and how the report names it
FIELDS = {
    "cyclonev": CAMPOS,
    "xcu": ["luts", "registers", "dsp", "bram18", "lutram"],
}
TITLES = {
    "cyclonev": ("Yosys synth_intel_alm, Cyclone V", ["LUTs", "registers", "multipliers", "M10K", "MLAB"]),
    "xcu": ("Yosys synth_xilinx, Kintex UltraScale",
            ["LUTs", "registers", "DSP48E2", "BRAM (18 kb)", "LUTs as memory"]),
}


def sintetiza(onde, arquivos, topo, parametros=None, fpga="cyclonev", dsp=True):
    """the cell count by type, or the error as text. `arquivos` are relative to the folder `onde`.
    parametros "sapho": the processor `topo` alone, in its folder onde/topo/topo; "conjunto": a
    processor that comes in `arquivos`, with what is connected to it. fpga: "cyclonev" or "xcu"
    (Kintex UltraScale); dsp=False makes the products in logic"""
    onde = pathlib.Path(onde)
    try:
        yosys, abc = tools.find("yosys"), tools.find("yosys-abc")
        sapho = tools.yanc() / "SAPHO" if parametros in ("sapho", "conjunto") else None
    except SienaError as e:
        return str(e)
    with tempfile.TemporaryDirectory() as tmp:
        saida = pathlib.Path(tmp) / "stat.json"
        ler = "read_verilog"
        if parametros in ("sapho", "conjunto"):
            fonte = (sapho / "processor.v").read_text(encoding="utf-8")
            if fonte.count(GUARDA) != 2:
                return "YANC's processor.v changed: the $readmemb guards are not where they were"
            copia = pathlib.Path(tmp) / "processor.v"
            copia.write_text(fonte.replace(GUARDA, "\tinitial $readmemb(FNAME, mem);\n"), encoding="utf-8")
            nucleo = [copia] + [sapho / f for f in ("core.v", "ula.v", "addr_dec.v", "instr_dec.v")]
            if parametros == "sapho":
                arquivos, onde = nucleo + [topo + ".v"], onde / topo / topo
            else:
                arquivos = nucleo + list(arquivos)
            ler = "read_verilog -defer"
        # forward slashes, which the Yosys script takes on any system
        roteiro = "%s %s; " % (ler, " ".join(pathlib.Path(a).as_posix() for a in arquivos))
        if fpga == "xcu":
            # abc9 takes the path of ABC from the scratchpad
            roteiro = "scratchpad -set abc9.exe %s; %s" % (abc.as_posix(), roteiro)
            roteiro += "synth_xilinx -family xcu -top %s -noiopad -noclkbuf -flatten -abc9%s; " % (
                topo, "" if dsp else " -nodsp")
            roteiro += "tee -q -o %s stat -json" % saida.as_posix()
        else:
            roteiro += "synth_intel_alm -family cyclonev -top %s -noiopad -noclkbuf%s -run :map_luts; " % (
                topo, "" if dsp else " -nodsp")
            roteiro += FIM.format(abc=abc.as_posix(), json=saida.as_posix())
        try:
            r = subprocess.run([str(yosys), "-q", "-p", roteiro], cwd=onde, capture_output=True,
                               encoding="utf-8", errors="replace", env=tools.environment(yosys), timeout=LIMITE)
        except subprocess.TimeoutExpired:
            return "took more than %d s" % LIMITE
        except OSError as e:
            return "could not run Yosys (%s)" % e
        if r.returncode == -9:
            return "Yosys was killed (signal 9), most likely for lack of memory: the circuit is too large for this machine"
        if r.returncode or not saida.exists():
            linhas = (r.stdout + r.stderr).strip().splitlines()
            return linhas[-1][:200] if linhas else "Yosys stopped with code %d and no message" % r.returncode
        d = json.load(open(saida, encoding="utf-8"))
        return d["design"]["num_cells_by_type"]


def resume(celulas, fpga="cyclonev"):
    """the counts of FIELDS[fpga] from a cell count, or the error: for Cyclone V LUTs, registers,
    multipliers, M10K and MLAB"""
    if isinstance(celulas, str):
        return ["error: " + celulas] + [""] * 4
    soma = lambda *prefixos: sum(n for t, n in celulas.items() if t.startswith(prefixos))  # noqa: E731
    if fpga == "xcu":
        return [soma("LUT"), soma("FD"), soma("DSP48E2"), soma("RAMB18") + 2 * soma("RAMB36"),
                soma("RAM16", "RAM32", "RAM64", "RAM128", "RAM256", "SRL")]
    return [soma("MISTRAL_ALUT"), soma("MISTRAL_FF"), soma("MISTRAL_MUL"), soma("MISTRAL_M10K"), soma("MISTRAL_MLAB")]
