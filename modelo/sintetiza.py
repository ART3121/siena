"""Sintetiza as NPUs, os circuitos dedicados, o do alkaid, os SAPHOs e os SAPHOs com NPU para Cyclone V, com o Yosys da AURORA.

Uso, da raiz do projeto:

    python3 modelo/sintetiza.py [SEÇÃO ...]

As seções são npu, serie, dedicado, alkaid, sapho e sapho_npu; sem argumentos, todas. Só as
pedidas são sintetizadas de novo: as outras ficam como estavam em
medidas/sintese.json. Grava medidas/sintese.md. Para cada circuito, o que o Yosys conta depois de
mapear (synth_intel_alm, família cyclonev): LUTs (as células ALUT, incluídas
as de soma), registros, multiplicadores (blocos DSP), blocos de memória M10K
e memórias em LUT (MLAB).

É estimativa de síntese, não resultado do Quartus: não há posicionamento,
roteamento nem frequência máxima, e a contagem do Quartus para o mesmo
Verilog pode ser outra. Serve para comparar os circuitos entre si.

O Yosys do bundle é chamado direto, e não por `aurora synth`, porque procura
o ABC numa pasta do bundle onde ele não está; aqui o roteiro de
synth_intel_alm para antes do mapeamento em LUTs e os passos finais são
repetidos com o caminho do ABC (abc9 -exe).

O circuito do alkaid só entra se gerado/alkaid_NOME/ existir (compara_alkaid.py).

Os SAPHOs são os processadores de demo_sapho.py que já foram compilados
(NOME/NOME/NOME.v). O processor.v do SAPHO pula o $readmemb das duas memórias
quando a macro YOSYS existe, e o Yosys sempre a define: com as memórias sem
conteúdo ele apaga o processador inteiro e a contagem dá zero. Por isso a
síntese do SAPHO usa uma cópia temporária de processor.v sem essas duas
guardas (o bundle não é alterado), lê os módulos com -defer, para o
$readmemb valer com o nome de arquivo de cada processador, e roda na pasta
do processador, onde estão os .mif.

Os SAPHOs com NPU são os conjuntos de demo_sapho_npu.py que já foram gerados
e compilados: o processador, adaptadores/link_sapho.v e a rede em série,
sintetizados juntos, e o processador sozinho, para ver quanto dele sobrou.
O conjunto é sintetizado da raiz do projeto, por causa dos caminhos dos
.hex da rede, e os .mif do processador são copiados para lá (a AURORA faz o
mesmo quando simula; o git não os guarda).
"""
import concurrent.futures
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from compila_npu import compila  # noqa: E402
import compila_npu  # noqa: E402
from demo_dedicado import SERIE  # noqa: E402
from demo_npu import PEDIDOS  # noqa: E402
from demo_sapho import SAPHOS  # noqa: E402
from demo_sapho_npu import CONJUNTOS  # noqa: E402
from gera_dedicado import ciclos, descreve, gera, gera_serie  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent

def bundle():
    """a pasta do bundle da AURORA: a que `aurora tools` informa, ou a do Linux"""
    try:
        r = subprocess.run(["aurora", "tools", "--json"], capture_output=True, encoding="utf-8", timeout=60)
        return pathlib.Path(json.loads(r.stdout)["root"])
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return pathlib.Path.home() / ".local/share/aurora/toolchain"


BUNDLE = bundle()
BIN = BUNDLE / "oss-cad-suite/bin"
SAPHO = BUNDLE / "yanc/SAPHO"
EXE = ".exe" if os.name == "nt" else ""
# no Windows o yosys.exe do bundle precisa das bibliotecas de oss-cad-suite/lib
AMBIENTE = dict(os.environ, PATH=os.pathsep.join([str(BIN), str(BIN.parent / "lib"), os.environ.get("PATH", "")]))
GUARDA = "`ifdef YOSYS\n\t// Yosys ignores this\n`else\n\tinitial $readmemb(FNAME, mem);\n`endif\n"
SAIDA = RAIZ / "medidas" / "sintese.md"
GUARDADO = RAIZ / "medidas" / "sintese.json"
LIMITE = 1800       # segundos por circuito

DEDICADOS = [
    ("jet_linear", [1, 5]),
    ("jet_mlp_b", [3, 8, 16, 53]),
    ("jet_tagger", [4, 8, 16, 32, 64, 133, 266, 532]),
    ("jet_podada", [4, 133]),
]
ALKAID = ["jet_mlp_b", "jet_tagger"]

PORTAS_NPU = [("input", "clk"), ("input", "rst"), ("input", "cfg_escreve"), ("input [1:0]", "cfg_qual"),
              ("input [23:0]", "cfg_ender"), ("input [AB-1:0]", "cfg_dado"), ("input", "x_valido"),
              ("input [XB-1:0]", "x_dado"), ("output", "x_pronto"), ("output", "y_valido"),
              ("output [NM*XB-1:0]", "y_dado"), ("output", "fim")]

FIM = ("techmap -map +/intel_alm/common/abc9_map.v; abc9 -exe {abc} -maxlut 6 -W 600; "
       "techmap -map +/intel_alm/common/abc9_unmap.v; techmap -map +/intel_alm/common/alm_map.v; "
       "opt -fast; clean; hierarchy -check; tee -q -o {json} stat -json")


def sintetiza(arquivos, topo, parametros=None):
    """devolve a contagem de células por tipo, ou o erro"""
    with tempfile.TemporaryDirectory() as tmp:
        saida = pathlib.Path(tmp) / "stat.json"
        onde, ler = RAIZ, "read_verilog"
        if parametros in ("sapho", "conjunto"):
            # um processador com as memórias inicializadas (ver o cabeçalho)
            fonte = (SAPHO / "processor.v").read_text(encoding="utf-8")
            if fonte.count(GUARDA) != 2:
                return "o processor.v do bundle mudou: as guardas do $readmemb não estão onde estavam"
            copia = pathlib.Path(tmp) / "processor.v"
            copia.write_text(fonte.replace(GUARDA, "\tinitial $readmemb(FNAME, mem);\n"), encoding="utf-8")
            nucleo = [copia] + [SAPHO / f for f in ("core.v", "ula.v", "addr_dec.v", "instr_dec.v")]
            if parametros == "sapho":       # o processador `topo`, sozinho, na pasta dele
                arquivos, onde = nucleo + [topo + ".v"], RAIZ / topo / topo
            else:                           # o processador vem em `arquivos`, com o adaptador e a rede
                arquivos = nucleo + list(arquivos)
            ler, parametros = "read_verilog -defer", None
        if parametros:
            # os parâmetros entram por um módulo de cima (o chparam do Yosys não aceita valor negativo)
            topo_v = pathlib.Path(tmp) / "topo.v"
            topo_v.write_text("module topo (%s);\n%s\n%s #(%s) u (%s);\nendmodule\n" % (
                ", ".join(p[1] for p in PORTAS_NPU),
                "\n".join("%s %s;" % p for p in PORTAS_NPU).replace("AB", str(parametros["AB"])).replace("XB", str(parametros["XB"])).replace("NM", str(parametros["NM"])),
                topo, ", ".join(".%s(%d)" % p for p in parametros.items()),
                ", ".join(".%s(%s)" % (p[1], p[1]) for p in PORTAS_NPU)), encoding="utf-8")
            arquivos, topo = list(arquivos) + [topo_v], "topo"
        # os caminhos com barra para a frente, que o roteiro do Yosys aceita em qualquer sistema
        roteiro = "%s %s; " % (ler, " ".join(pathlib.Path(a).as_posix() for a in arquivos))
        roteiro += "synth_intel_alm -family cyclonev -top %s -noiopad -noclkbuf -run :map_luts; " % topo
        roteiro += FIM.format(abc=(BIN / ("yosys-abc" + EXE)).as_posix(), json=saida.as_posix())
        try:
            r = subprocess.run([str(BIN / ("yosys" + EXE)), "-q", "-p", roteiro], cwd=onde, capture_output=True,
                               encoding="utf-8", errors="replace", env=AMBIENTE, timeout=LIMITE)
        except subprocess.TimeoutExpired:
            return "passou de %d s" % LIMITE
        if r.returncode or not saida.exists():
            linhas = (r.stdout + r.stderr).strip().splitlines()
            return linhas[-1][:200] if linhas else "o Yosys parou com código %d, sem mensagem" % r.returncode
        d = json.load(open(saida, encoding="utf-8"))
        return d["design"]["num_cells_by_type"]


def resume(celulas):
    if isinstance(celulas, str):
        return ["erro: " + celulas] + [""] * 4
    soma = lambda prefixo: sum(n for t, n in celulas.items() if t.startswith(prefixo))  # noqa: E731
    return [soma("MISTRAL_ALUT"), soma("MISTRAL_FF"), soma("MISTRAL_MUL"), soma("MISTRAL_M10K"), soma("MISTRAL_MLAB")]


def tarefas_npu():
    tarefas = []
    for nome, redes, mult, esparsa in PEDIDOS:
        npu, _ = compila([RAIZ / "redes" / r for r in redes], 1, mult, esparsa)
        par = {k: npu[k] for k in compila_npu.NOMES}
        blocos = [b for b, tem in (("ReLU", npu["TEM_RELU"]), ("conv1D", npu["TEM_CONV"]),
                                   ("deslocador variável", npu["DESLOCA_FIXO"] < 0),
                                   ("%d MACs" % mult, mult > 1), ("pula nulos", esparsa)) if tem]
        tarefas.append(("npu", nome, [", ".join(blocos) or "nenhum", "%d" % npu["PMAX"]],
                        ["rtl/mac.v", "rtl/ram.v", "rtl/npu.v"], "npu", par))
    compila([RAIZ / "redes/jet_tagger", RAIZ / "redes/jet_mlp_b"])      # o roteiro padrão de volta
    return tarefas


def tarefas_dedicado():
    tarefas = []
    for nome, botoes in DEDICADOS:
        for mult in botoes:
            destino, plano, camadas = gera(RAIZ / "redes" / nome, mult, 30)
            lat = sum(ciclos(c, f) for c, f in zip(camadas, plano))
            tarefas.append(("dedicado", "%s, botão %d" % (nome, mult), [descreve(plano), "%d" % lat],
                            ["rtl/macp.v", "rtl/rom.v", "rtl/densa.v", destino.relative_to(RAIZ) / "rede.v"],
                            "rede_" + nome, None))
    return tarefas


def tarefas_serie():
    tarefas = []
    for nome, nm, esparsa in SERIE:
        destino, npu, lat = gera_serie(RAIZ / "redes" / nome, nm, 30, esparsa)
        tarefas.append(("serie", "%s, %d MACs%s" % (nome, nm, ", pula nulos" if esparsa else ""),
                        ["%d" % nm, "%d" % lat],
                        ["rtl/mac.v", "rtl/ram.v", "rtl/npu.v", destino.relative_to(RAIZ) / "rede.v"],
                        "rede_" + nome, None))
    return tarefas


def tarefas_alkaid():
    tarefas = []
    for nome in ALKAID:
        pasta = RAIZ / "gerado" / ("alkaid_" + nome)
        if pasta.exists():
            meta = json.load(open(pasta / "metadata.json", encoding="utf-8"))
            fontes = [f.relative_to(RAIZ) for f in sorted(pasta.glob("src/**/*.v")) if "wrapper" not in f.name]
            tarefas.append(("alkaid", nome, ["0", "%d" % meta["latency"]], fontes, meta["top_module"], None))
    return tarefas


def tarefas_sapho():
    medido = RAIZ / "medidas" / "sapho.json"
    medido = json.load(open(medido, encoding="utf-8")) if medido.exists() else {}
    tarefas = []
    for rede, forma, bits in SAPHOS:
        nome = "%s_%s%s" % (rede, forma, "" if bits == 32 else "_b%d" % bits)
        if (RAIZ / nome / nome / (nome + ".v")).exists():
            lat = "%d" % medido[nome]["latencia"] if nome in medido else "?"
            tarefas.append(("sapho", nome, ["%d" % bits, lat], [], nome, "sapho"))
    return tarefas


def tarefas_sapho_npu():
    medido = RAIZ / "medidas" / "sapho_npu.json"
    medido = json.load(open(medido, encoding="utf-8")) if medido.exists() else {}
    tarefas, vistos = [], set()
    for nome, m in medido.items():
        proc = m["processador"]
        fonte = RAIZ / proc / proc / (proc + ".v")
        if (m["rede"], m["mult"], m["sem_laco"]) not in CONJUNTOS or not fonte.exists() or not (RAIZ / "gerado" / nome / "conjunto.v").exists():
            continue
        if proc not in vistos:
            vistos.add(proc)
            for mif in fonte.parent.glob("*.mif"):
                shutil.copyfile(mif, RAIZ / mif.name)
            tarefas.append(("sapho_npu", "%s, só o processador" % proc, ["%d" % m["bits"], ""], [], proc, "sapho"))
        tarefas.append(("sapho_npu", "%s com a NPU de %s, %d MAC%s" % (proc, m["rede"], m["mult"], "" if m["mult"] == 1 else "s"),
                        ["%d" % m["bits"], "%d" % m["latencia"]],
                        [fonte.relative_to(RAIZ), "rtl/mac.v", "rtl/ram.v", "rtl/npu.v", "adaptadores/link_sapho.v",
                         "gerado/%s/conjunto.v" % nome], nome, "conjunto"))
    return tarefas


SECOES = {"npu": tarefas_npu, "serie": tarefas_serie, "dedicado": tarefas_dedicado, "alkaid": tarefas_alkaid,
          "sapho": tarefas_sapho, "sapho_npu": tarefas_sapho_npu}


def main():
    pedidas = sys.argv[1:] or list(SECOES)
    assert all(p in SECOES for p in pedidas), "seções: %s" % ", ".join(SECOES)
    guardadas = json.load(open(GUARDADO, encoding="utf-8")) if GUARDADO.exists() else []
    tarefas = [t for secao in pedidas for t in SECOES[secao]()]

    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        futuros = [ex.submit(sintetiza, t[3], t[4], t[5]) for t in tarefas]
        resultados = []
        for t, f in zip(tarefas, futuros):
            resultados.append(resume(f.result()))
            print("%-9s %-32s %s" % (t[0], t[1], resultados[-1]), flush=True)

    # uma linha por circuito: seção, rótulo, as duas colunas próprias da seção, as cinco contagens
    linhas = [l for l in guardadas if l[0] not in pedidas]
    linhas += [[t[0], t[1], t[2], r] for t, r in zip(tarefas, resultados)]
    SAIDA.parent.mkdir(exist_ok=True)
    json.dump(linhas, open(GUARDADO, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=0)

    cab = {"npu": "| conjunto | blocos gerados | memória de pesos | LUTs | registros | multiplicadores | M10K | MLAB |",
           "dedicado": "| circuito | multiplicadores por camada | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "serie": "| circuito | MACs | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "alkaid": "| rede | multiplicadores pedidos | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "sapho": "| processador | palavra (bits) | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "sapho_npu": "| circuito | palavra (bits) | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |"}
    titulo = {"npu": "NPU, uma por conjunto de redes", "dedicado": "Circuito dedicado em camadas, por botão",
              "serie": "Circuito dedicado em série (a rede fixa em memória)",
              "alkaid": "Circuito do alkaid (todo em paralelo, registro a cada 5 somadores)",
              "sapho": "A rede em C± em um processador SAPHO (programa e pesos em memória)",
              "sapho_npu": "Um processador SAPHO com a NPU da rede no link (o processador, o adaptador e a rede em série)"}
    texto = ["# Síntese para Cyclone V com o Yosys", "",
             "Escrito por modelo/sintetiza.py. Contagem de células depois de synth_intel_alm (família",
             "cyclonev), sem pinos. É estimativa de síntese: não há posicionamento, roteamento nem",
             "frequência máxima, e o Quartus pode contar diferente. LUTs inclui as células de soma.",
             "MLAB é contado em células de 32 palavras de 1 bit (a regra do Yosys para memória em LUT).", ""]
    for secao in SECOES:
        da_secao = [l for l in linhas if l[0] == secao]
        if da_secao:
            texto += ["## " + titulo[secao], "", cab[secao], "|---|---|---|---|---|---|---|---|"]
            texto += ["| %s | %s | %s |" % (l[1], " | ".join(l[2]), " | ".join(str(v) for v in l[3])) for l in da_secao]
            texto.append("")
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text("\n".join(texto), encoding="utf-8", newline="\n")
    print("escrito", SAIDA.relative_to(RAIZ))


if __name__ == "__main__":
    main()
