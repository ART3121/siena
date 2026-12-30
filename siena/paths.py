"""Where everything lives. Every module takes its paths from here.

There are two kinds of hardware, and they never share a folder:

HARDWARE    SIENA's own hardware, written by hand (hardware/): the modules,
            their testbenches and test vectors, and the AURORA project that
            simulates them (hardware/siena.spf)
GERADO      what SIENA generates (build/, not in git): one folder per
            circuit. It holds a copy of the modules of hardware/modules/
            that the circuit uses, in modules/, so the folder can be sent
            alone and still simulates and synthesizes

MODULOS     every module of hardware/modules/, absolute paths
MODELOS     the testbench templates the generators fill (siena/templates/)
VETORES     test vectors of the hand-written testbenches
REDES       one folder per example network
MEDIDAS     where measured tables go, for the scripts that write them (results/)

A generated folder is marked by its siena.json, whose "project" entry lists
what simulation and synthesis need: the sources in order, the top module,
the testbench and the SAPHO processors. AURORA is not needed; siena generate
--aurora also writes an AURORA project (NAME.spf) from that list.

The paths written inside generated Verilog ($readmemh, INIT_FILE) are
relative to the circuit's own folder, where simulation and synthesis run:
use rel() for those.
"""
import json
import pathlib
import re
import shutil
import subprocess

PACOTE = pathlib.Path(__file__).resolve().parent
RAIZ = PACOTE.parent
# an installed copy of the package carries the modules in siena/hardware/; in the repository they
# are the ones of hardware/
HARDWARE = PACOTE / "hardware" if (PACOTE / "hardware" / "modules").is_dir() else RAIZ / "hardware"
TB = HARDWARE / "tb"
VETORES = TB / "vectors"
MODELOS = PACOTE / "templates"
GERADO = RAIZ / "build"
QUARTUS = GERADO / "quartus"
REDES = RAIZ / "networks"
MEDIDAS = RAIZ / "results"

MODULOS = [str(p) for p in sorted((HARDWARE / "modules").rglob("*.v"))]

# an instance line: the module name, then a parameter list or an instance name and its port list
INSTANCIA = re.compile(r"^\s*(\w+)\s*(?:#\s*\(|\w+\s*\()", re.M)


class SienaError(Exception):
    """an error the user can fix: the command line shows its message, without a traceback"""


MARCA = "siena.json"


def projeto_de(caminho):
    """the generated folder that holds a path: the nearest folder with a siena.json"""
    p = pathlib.Path(caminho).resolve()
    for d in [p] + list(p.parents):
        if (d / MARCA).exists():
            return d
    raise ValueError("%s is not inside a generated circuit's folder" % p)


def rel(caminho):
    """a path as the simulation and the synthesis see it: relative to its circuit's folder, with /"""
    p = pathlib.Path(caminho).resolve()
    return p.relative_to(projeto_de(p)).as_posix()


def mostra(caminho):
    """a path as the user sees it: relative to the current folder when it is inside it"""
    p = pathlib.Path(caminho).resolve()
    try:
        return p.relative_to(pathlib.Path.cwd()).as_posix()
    except ValueError:
        return p.as_posix()


def le_marca(pasta):
    return json.loads((pathlib.Path(pasta) / MARCA).read_text(encoding="utf-8"))


def grava_marca(pasta, dados):
    (pathlib.Path(pasta) / MARCA).write_text(json.dumps(dados, indent=1, ensure_ascii=False) + "\n",
                                             encoding="utf-8")


def projeto(pasta):
    """the "project" entry of a generated folder: name, sources, top, testbench, processors"""
    return le_marca(pasta)["project"]


def _muda_projeto(pasta, **campos):
    dados = le_marca(pasta)
    dados["project"].update(campos)
    grava_marca(pasta, dados)


def pasta_gerada(nome, base=None):
    """the folder of one generated circuit (BASE/NAME; BASE is build/ unless given), marked with a
    siena.json that has an empty project"""
    base = pathlib.Path(base or GERADO).resolve()
    pasta = base / nome
    pasta.mkdir(parents=True, exist_ok=True)
    dados = le_marca(pasta) if (pasta / MARCA).exists() else {}
    if "project" not in dados:
        dados["project"] = {"name": nome, "sources": [], "top": None, "testbench": None, "processors": []}
        grava_marca(pasta, dados)
    return pasta


def pasta_saida(saida, nome):
    """the folder a generator writes: `saida` when given, otherwise build/NAME"""
    if saida:
        saida = pathlib.Path(saida).resolve()
        return pasta_gerada(saida.name, saida.parent)
    return pasta_gerada(nome)


def registra_processador(pasta, nome):
    """a SAPHO processor of the folder: its program is NAME/NAME.cmm, and YANC writes NAME/NAME/"""
    pasta = pathlib.Path(pasta)
    (pasta / nome).mkdir(parents=True, exist_ok=True)
    procs = projeto(pasta)["processors"]
    if nome not in procs:
        _muda_projeto(pasta, processors=procs + [nome])
    return pasta / nome


def modulos_usados(fontes):
    """the modules of hardware/modules/ that the sources instance, and the ones those instance"""
    por_nome = {}
    for m in MODULOS:
        for nome in re.findall(r"^\s*module\s+(\w+)", pathlib.Path(m).read_text(encoding="utf-8"), re.M):
            por_nome[nome] = pathlib.Path(m)
    usados, falta = [], [pathlib.Path(f) for f in fontes]
    while falta:
        texto = falta.pop().read_text(encoding="utf-8")
        for nome in INSTANCIA.findall(texto):
            m = por_nome.get(nome)
            if m and m not in usados:
                usados.append(m)
                falta.append(m)
    # in the order of the file names, not of the folders: Yosys gives a few LUTs more or less with the
    # order it reads the files in, and moving a module to another folder must not change the area
    return sorted(usados, key=lambda m: m.name)


def arquivos_do_projeto(destino):
    """the design files of a generated folder, in order (relative to the folder)"""
    return list(projeto(destino)["sources"])


def fecha_projeto(destino, fontes=(), topo=None, tb=None):
    """records the circuit's sources (paths relative to the folder), copies in modules/ the modules of
    hardware/modules/ they use, and records the top module and the testbench"""
    destino = pathlib.Path(destino)
    base = HARDWARE / "modules"
    copias = []
    for m in modulos_usados([destino / f for f in fontes]):
        alvo = destino / "modules" / m.relative_to(base)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(m, alvo)
        copias.append(rel(alvo))
    for velho in sorted((destino / "modules").glob("**/*.v")):
        if rel(velho) not in copias:
            velho.unlink()
    for pasta in sorted((destino / "modules").glob("**/"), reverse=True):   # the folders left empty
        if pasta.is_dir() and not any(pasta.iterdir()):
            pasta.rmdir()
    _muda_projeto(destino, sources=copias + list(fontes), top=topo, testbench=tb)
    return destino


def aurora(destino, *args):
    """runs aurora in a folder; returns the output, stops on an error"""
    try:
        r = subprocess.run(["aurora"] + list(args), cwd=destino, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    except OSError:
        raise SienaError("aurora is not installed (it is optional: only --aurora needs it)") from None
    if r.returncode:
        raise SienaError("aurora %s, in %s:\n%s" % (" ".join(args), mostra(destino), r.stdout + r.stderr))
    return r.stdout + r.stderr


def projeto_aurora(destino):
    """also writes the folder as an AURORA project, NAME.spf, from its siena.json: optional, to open the
    output in the AURORA IDE"""
    destino = pathlib.Path(destino)
    p = projeto(destino)
    spf = destino / (destino.name + ".spf")
    if spf.exists():
        spf.unlink()
    aurora(destino.parent, "new", destino.name, "--dir", str(destino.parent))
    for proc in p["processors"]:
        # proc add writes a new NAME/NAME.cmm and refuses an existing one: the processor's folder steps
        # aside while it runs, and comes back in place of the one AURORA wrote
        fora = destino / (".siena_" + proc)
        (destino / proc).rename(fora)
        try:
            aurora(destino, "proc", "add", proc)
        finally:
            if (destino / proc).exists():
                shutil.rmtree(destino / proc)
            fora.rename(destino / proc)
    if p["sources"]:
        aurora(destino, "add", *p["sources"])
    if p["top"]:
        aurora(destino, "top", p["top"])
    if p["testbench"]:
        aurora(destino, "add", "--tb", p["testbench"])
    return spf
