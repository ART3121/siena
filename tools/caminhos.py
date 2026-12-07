"""Where everything lives. Every script takes its paths from here.

There are two kinds of hardware, and they never share a folder:

HARDWARE    SIENA's own hardware, written by hand (hardware/): the modules,
            their testbenches and test vectors, and the AURORA project that
            simulates them (hardware/siena.spf)
GERADO      what SIENA generates (build/, not in git): one folder per
            circuit, the SAPHO processors, the Quartus projects. It is an
            AURORA project of its own (build/build.spf), which takes the
            modules from hardware/modules/; prepara_build() creates it

PROJETO     the AURORA project where the tools simulate: GERADO. The paths
            written inside generated Verilog (includes, $readmemh) are
            relative to it: use rel() for those
MODULOS     every module of hardware/modules/, absolute paths
MODELOS     the testbench templates the generators fill (tools/templates/)
VETORES     test vectors of the hand-written testbenches
REDES       one folder per network
MEDIDAS     measured numbers and figures (results/)
"""
import json
import pathlib
import subprocess

RAIZ = pathlib.Path(__file__).resolve().parent.parent
HARDWARE = RAIZ / "hardware"
TB = HARDWARE / "tb"
VETORES = TB / "vectors"
MODELOS = RAIZ / "tools" / "templates"
GERADO = RAIZ / "build"
PROJETO = GERADO
QUARTUS = GERADO / "quartus"
REDES = RAIZ / "networks"
MEDIDAS = RAIZ / "results"

MODULOS = [str(p) for p in sorted((HARDWARE / "modules").glob("*/*.v"))]


def rel(caminho):
    """a path as the simulation and the synthesis see it: relative to PROJETO, with /"""
    return pathlib.Path(caminho).resolve().relative_to(PROJETO).as_posix()


def mostra(caminho):
    """a path as the user sees it: relative to the repository"""
    return pathlib.Path(caminho).resolve().relative_to(RAIZ).as_posix()


def prepara_build():
    """creates build/ as an AURORA project, if it is not one, and adds the modules it lacks"""
    spf = GERADO / "build.spf"
    if not spf.exists():
        GERADO.mkdir(exist_ok=True)
        r = subprocess.run(["aurora", "new", "build", "--dir", str(RAIZ)], capture_output=True, text=True)
        if not spf.exists():
            raise SystemExit("could not create the AURORA project build/\n%s" % (r.stdout + r.stderr))
    feitos = {f["path"] for f in json.load(open(spf, encoding="utf-8"))["structure"]["synthesizableFiles"]}
    faltam = [m for m in MODULOS if m not in feitos]
    if faltam:
        r = subprocess.run(["aurora", "add"] + faltam, cwd=GERADO, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("could not add the modules to build/build.spf\n%s" % (r.stdout + r.stderr))
    return GERADO


def pasta_gerada(nome):
    """the folder of one generated circuit, inside the build project"""
    prepara_build()
    pasta = GERADO / nome
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta
