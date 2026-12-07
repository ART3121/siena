"""Where everything lives. Every script takes its paths from here.

RAIZ        the repository
PROJETO     the AURORA project (hardware/siena.spf). Simulation runs from it,
            so the paths written inside generated Verilog (includes, $readmemh)
            are relative to it: use rel() for those
RTL, TB     hand-written Verilog and testbenches
MODELOS     the testbench templates the generators fill
VETORES     test vectors read by the hand-written testbenches
GERADO      what the generators write (hardware/build/, not in git)
REDES       one folder per network
MEDIDAS     measured numbers and figures (results/)
"""
import pathlib

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PROJETO = RAIZ / "hardware"
RTL = PROJETO / "rtl"
TB = PROJETO / "tb"
MODELOS = PROJETO / "templates"
VETORES = TB / "vectors"
GERADO = PROJETO / "build"
QUARTUS = GERADO / "quartus"
REDES = RAIZ / "networks"
MEDIDAS = RAIZ / "results"

# the core Verilog, relative to PROJETO, as the synthesis scripts list it
NUCLEO_NPU = ["rtl/core/mac.v", "rtl/mem/ram.v", "rtl/core/npu.v"]
NUCLEO_DENSA = ["rtl/core/mac_par.v", "rtl/mem/rom.v", "rtl/core/dense.v"]
ADAPTADOR_LINK = "rtl/adapters/link_sapho.v"


def rel(caminho):
    """a path as the simulation and the synthesis see it: relative to PROJETO, with /"""
    return pathlib.Path(caminho).resolve().relative_to(PROJETO).as_posix()


def mostra(caminho):
    """a path as the user sees it: relative to the repository"""
    return pathlib.Path(caminho).resolve().relative_to(RAIZ).as_posix()
