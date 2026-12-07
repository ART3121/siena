"""Where everything lives. Every module takes its paths from here.

There are two kinds of hardware, and they never share a folder:

HARDWARE    SIENA's own hardware, written by hand (hardware/): the modules,
            their testbenches and test vectors, and the AURORA project that
            simulates them (hardware/siena.spf)
GERADO      what SIENA generates (build/, not in git): one folder per
            circuit, and each folder is an AURORA project of its own
            (build/NAME/NAME.spf). It holds a copy of the modules of
            hardware/modules/ that the circuit uses, in modules/, so the
            folder can be sent alone and still simulates and synthesizes

MODULOS     every module of hardware/modules/, absolute paths
MODELOS     the testbench templates the generators fill (siena/templates/)
VETORES     test vectors of the hand-written testbenches
REDES       one folder per network
MEDIDAS     measured numbers and figures (results/)

The paths written inside generated Verilog ($readmemh, INIT_FILE) are
relative to the circuit's own folder, where AURORA and the synthesis run:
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

MODULOS = [str(p) for p in sorted((HARDWARE / "modules").glob("*/*.v"))]

# an instance line: the module name, then a parameter list or an instance name and its port list
INSTANCIA = re.compile(r"^\s*(\w+)\s*(?:#\s*\(|\w+\s*\()", re.M)


class SienaError(Exception):
    """an error the user can fix: the command line shows its message, without a traceback"""


def projeto_de(caminho):
    """the circuit's AURORA project that holds a path: the nearest folder NAME with a NAME.spf"""
    p = pathlib.Path(caminho).resolve()
    for d in [p] + list(p.parents):
        if (d / (d.name + ".spf")).exists():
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


def aurora(destino, *args):
    """runs aurora in a circuit's project; returns the output, stops on an error"""
    r = subprocess.run(["aurora"] + list(args), cwd=destino, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode:
        raise SienaError("aurora %s, in %s:\n%s" % (" ".join(args), mostra(destino), r.stdout + r.stderr))
    return r.stdout + r.stderr


def pasta_gerada(nome, base=None):
    """the folder of one generated circuit, as an AURORA project (BASE/NAME/NAME.spf; BASE is build/
    unless given)"""
    base = pathlib.Path(base or GERADO).resolve()
    pasta = base / nome
    pasta.mkdir(parents=True, exist_ok=True)
    if not (pasta / (nome + ".spf")).exists():
        aurora(base, "new", nome, "--dir", str(base))
    return pasta


def pasta_saida(saida, nome):
    """the folder a generator writes: `saida` when given (its last name is the project's name),
    otherwise build/NAME"""
    if saida:
        saida = pathlib.Path(saida).resolve()
        return pasta_gerada(saida.name, saida.parent)
    return pasta_gerada(nome)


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
    return sorted(usados)


def arquivos_do_projeto(destino):
    """the design files of a circuit's project, as its .spf lists them (relative to the folder)"""
    spf = json.load(open(destino / (destino.name + ".spf"), encoding="utf-8"))
    return [f["path"] for f in spf["structure"]["synthesizableFiles"]]


def fecha_projeto(destino, fontes=(), topo=None, tb=None):
    """puts in the circuit's project its sources (paths relative to the folder), a copy in modules/
    of the modules of hardware/modules/ they use, the top module and the testbench"""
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
    queridos = copias + list(fontes)
    atuais = arquivos_do_projeto(destino)
    sai = [p for p in atuais if p not in queridos and (p.startswith("modules/") or not (destino / p).exists())]
    entra = [p for p in queridos if p not in atuais]
    if sai:
        aurora(destino, "remove", *sai)
    if entra:
        aurora(destino, "add", *entra)
    if topo:
        aurora(destino, "top", topo)
    if tb:
        spf = json.load(open(destino / (destino.name + ".spf"), encoding="utf-8"))
        if tb not in [f["path"] for f in spf["structure"]["testbenchFiles"]]:
            aurora(destino, "add", "--tb", tb)
    return destino
