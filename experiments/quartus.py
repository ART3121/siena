"""Compila circuitos gerados no Quartus, para Cyclone V, e mede área e frequência máxima.

Uso, da raiz do projeto:

    python3 experiments/quartus.py [--periodo NS] [--dispositivo PEÇA] [PASTA ...]

PASTA é o nome de uma pasta de build/ (padrão: as cinco da CNN de referência
em série). Cada circuito passa por quartus_map, quartus_fit e quartus_sta, e o
resultado vai para results/quartus.json e results/quartus.md. Os circuitos que
não foram pedidos ficam na tabela como estavam.

Para comparar, `sapho:CAMINHO` no lugar de PASTA compila um processador SAPHO
que o YANC já compilou: CAMINHO é a pasta com NOME.v e os .mif, e a biblioteca
do processador vem do bundle da AURORA. `--latencia N` anota os ciclos por
inferência dele, que este script não mede.

O Quartus é o de QUARTUS_ROOTDIR. O projeto de cada circuito é montado em
build/quartus/PASTA/, com cópias dos arquivos do projeto da AURORA de
build/PASTA/ (os módulos que ele usa e o que foi gerado) nos mesmos caminhos
relativos, porque o $readmemh das memórias usa caminhos a partir da pasta do
circuito.

O que é medido, e como:

- O circuito é o topo, sem nada em volta. Todas as portas menos o relógio são
  pinos virtuais (VIRTUAL_PIN): ficam dentro da FPGA, não gastam pino e não
  entram na conta de tempo. A frequência é a dos caminhos de registro a
  registro.
- O relógio é restrito ao período pedido (padrão: 10 ns). A frequência máxima
  é a que o quartus_sta informa, a menor entre os modelos lentos, e depende
  dessa restrição: o Quartus para de melhorar quando ela é atendida.
- Uma semente só (a padrão do Quartus). De uma semente para outra a
  frequência costuma variar alguns por cento; não foi medido aqui.
- Sem pinos de verdade, sem placa: é o resultado do posicionamento e do
  roteamento, não uma medida em bancada.
- Um arquivo de memória que o Quartus não lê (aviso crítico 127002) deixa a
  memória zerada, e a área sai menor do que a do circuito de verdade. Esses
  arquivos vão para nao_lidos, no .json, e para uma nota embaixo da tabela.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena import tools  # noqa: E402
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
TRABALHO = QUARTUS
SAIDA = MEDIDAS / "quartus.md"
GUARDADO = MEDIDAS / "quartus.json"
PADRAO = ["tile_cnn_serie_m%d" % m for m in (1, 2, 4, 8, 16)]
DISPOSITIVO = "5CSEBA6U23I7"        # a Cyclone V da DE10-Nano
LIMITE = 3600                       # segundos por passo do Quartus

SAPHO = ["processor.v", "core.v", "ula.v", "addr_dec.v", "instr_dec.v"]      # a biblioteca do processador, em YANC/SAPHO


def acha_quartus():
    raiz = os.environ.get("QUARTUS_ROOTDIR")
    assert raiz, "QUARTUS_ROOTDIR não está definida: aponte para a pasta quartus da instalação"
    for pasta in ("bin64", "bin"):
        if (pathlib.Path(raiz) / pasta).is_dir():
            return pathlib.Path(raiz) / pasta
    raise AssertionError("não achei bin64 nem bin em %s" % raiz)


def portas(texto):
    """as portas do topo de um net.v: (nome, é barramento)"""
    cab = re.search(r"module\s+(\w+)\s*\((.*?)\);", texto, re.S)
    achadas = []
    for decl in re.finditer(r"(input|output)\s+(?:reg\s+|wire\s+)?(?:signed\s+)?(\[[^\]]+\]\s*)?([^;()]*?)(?=\b(?:input|output)\b|$)",
                            cab.group(2), re.S):
        for nome in re.findall(r"\w+", re.sub(r"//[^\n]*", "", decl.group(3))):
            achadas.append((nome, bool(decl.group(2))))
    return cab.group(1), achadas


def nome_de(item):
    """o nome do circuito na tabela e na pasta de trabalho"""
    return "sapho_" + pathlib.Path(item[6:]).name if item.startswith("sapho:") else item


def monta(item, periodo, dispositivo):
    """escreve o projeto do Quartus em quartus/NOME e devolve a pasta e o topo"""
    pasta = TRABALHO / nome_de(item)
    if pasta.exists():
        shutil.rmtree(pasta)
    if item.startswith("sapho:"):
        # um processador SAPHO já compilado pelo YANC: PASTA/NOME.v e os .mif, mais a biblioteca do YANC
        origem = pathlib.Path(item[6:]).resolve()
        principal = origem / (origem.name + ".v")
        assert principal.exists(), "não há %s" % principal
        (pasta / "SAPHO").mkdir(parents=True)
        fontes = []
        for f in SAPHO:
            shutil.copyfile(tools.yanc() / "SAPHO" / f, pasta / "SAPHO" / f)
            fontes.append("SAPHO/" + f)
        for f in [principal] + sorted(origem.glob("*.mif")):
            shutil.copyfile(f, pasta / f.name)
        fontes.append(principal.name)
    else:
        origem = GERADO / item
        principal = origem / "net.v"
        assert principal.exists(), "não há %s" % mostra(principal)
        # os arquivos do projeto do circuito (os módulos que ele usa, em modules/, e o que foi gerado)
        # e as memórias, nos mesmos caminhos relativos: net.v e npu.v leem os .hex por esses caminhos
        fontes = arquivos_do_projeto(origem)
        for f in fontes + [rel(h) for h in sorted(origem.glob("**/*.hex"))]:
            (pasta / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origem / f, pasta / f)
    topo, lista = portas(principal.read_text(encoding="utf-8"))
    assert ("clk", False) in lista, "o topo não tem a porta clk"
    qsf = ['set_global_assignment -name FAMILY "Cyclone V"',
           "set_global_assignment -name DEVICE %s" % dispositivo,
           "set_global_assignment -name TOP_LEVEL_ENTITY %s" % topo,
           "set_global_assignment -name PROJECT_OUTPUT_DIRECTORY saida",
           "set_global_assignment -name NUM_PARALLEL_PROCESSORS 4",
           "set_global_assignment -name SDC_FILE rede.sdc"]
    qsf += ["set_global_assignment -name VERILOG_FILE %s" % f for f in fontes]
    qsf += ["set_instance_assignment -name VIRTUAL_PIN ON -to %s" % (p + "[*]" if barra else p)
            for p, barra in lista if p != "clk"]
    (pasta / "rede.qpf").write_text('PROJECT_REVISION = "rede"\n', encoding="utf-8")
    (pasta / "rede.qsf").write_text("\n".join(qsf) + "\n", encoding="utf-8")
    (pasta / "rede.sdc").write_text("create_clock -name clk -period %.3f [get_ports clk]\n" % periodo, encoding="utf-8")
    return pasta, topo


def numero(texto):
    return int(texto.replace(",", "").replace(".", ""))


def le_relatorios(pasta):
    """ALMs, registros, DSPs, M10K, bits de memória e a frequência máxima (MHz), dos relatórios do Quartus"""
    fit = (pasta / "saida" / "rede.fit.summary").read_text(encoding="utf-8", errors="replace")
    pega = lambda rotulo: re.search(rotulo + r"\s*:\s*([\d,.]+)", fit)  # noqa: E731
    r = {"alms": numero(pega(r"Logic utilization \(in ALMs\)").group(1)),
         "registros": numero(pega("Total registers").group(1)),
         "bits_memoria": numero(pega("Total block memory bits").group(1)),
         "m10k": numero(pega("Total RAM Blocks").group(1)),
         "dsps": numero(pega("Total DSP Blocks").group(1))}
    sta = (pasta / "saida" / "rede.sta.rpt").read_text(encoding="utf-8", errors="replace")
    fmax = {}
    for modelo, tabela in re.findall(r"; (Slow [^;\n]*?) Model Fmax Summary\s*;\n\+[-+]+\+\n;[^\n]*\n\+[-+]+\+\n((?:;[^\n]*\n)+)", sta):
        for linha in tabela.splitlines():
            campos = [c.strip() for c in linha.strip(";").split(";")]
            if len(campos) >= 3 and campos[2] == "clk":
                fmax[modelo] = float(campos[0].split()[0])
    assert fmax, "não achei a tabela de Fmax em rede.sta.rpt"
    r["fmax"] = min(fmax.values())
    r["fmax_por_modelo"] = fmax
    return r


def compila(item, periodo, dispositivo, bin_quartus):
    pasta, topo = monta(item, periodo, dispositivo)
    exe = ".exe" if os.name == "nt" else ""
    inicio = time.time()
    for passo in ("quartus_map", "quartus_fit", "quartus_sta"):
        r = subprocess.run([str(bin_quartus / (passo + exe)), "rede"], cwd=pasta, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=LIMITE)
        (pasta / (passo + ".log")).write_text(r.stdout + r.stderr, encoding="utf-8")
        if r.returncode:
            erros = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("Error")]
            return {"erro": "%s: %s" % (passo, erros[0][:300] if erros else "código %d" % r.returncode)}
    medido = le_relatorios(pasta)
    medido.update(topo=topo, periodo=periodo, dispositivo=dispositivo, segundos=round(time.time() - inicio))
    mapa = (pasta / "quartus_map.log").read_text(encoding="utf-8")
    medido["avisos_readmem"] = len(re.findall(r"(?i)warning.*readmem", mapa))
    medido["nao_lidos"] = sorted(set(re.findall(r"\(127002\)[^\n]*? File (\S+) --", mapa)))
    return medido


def latencia(nome):
    """a latência em ciclos, de results/dedicado.md (a tabela da forma em série), se estiver lá"""
    m = re.match(r"(\w+?)_serie_m(\d+)(_esparsa)?$", nome)
    arq = MEDIDAS / "dedicado.md"
    if not m or not arq.exists():
        return None
    for linha in arq.read_text(encoding="utf-8").splitlines():
        c = [x.strip() for x in linha.strip("|").split("|")]
        if len(c) >= 5 and c[0] == m.group(1) and c[1] == m.group(2) and (c[2] == "sim") == bool(m.group(3)):
            return int(c[3])
    return None


def escreve(guardado):
    texto = ["# Área e frequência no Quartus", "",
             "Escrito por experiments/quartus.py: quartus_map, quartus_fit e quartus_sta, com o topo sozinho e as",
             "portas em pinos virtuais. Fmax é a menor entre os modelos lentos, com uma semente e o relógio",
             "restrito ao período da coluna; o tempo por inferência é a latência dividida por essa Fmax.", "",
             "| circuito | dispositivo | período pedido (ns) | latência (ciclos) | ALMs | registros | DSPs | M10K | bits de memória | Fmax (MHz) | tempo por inferência (µs) |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for nome, m in guardado.items():
        if "erro" in m:
            texto.append("| %s | | | | erro: %s | | | | | | |" % (nome, m["erro"]))
            continue
        lat = m.get("latencia")
        texto.append("| %s | %s | %g | %s | %d | %d | %d | %d | %d | %.1f | %s |" % (
            nome, m["dispositivo"], m["periodo"], lat if lat else "?", m["alms"], m["registros"], m["dsps"],
            m["m10k"], m["bits_memoria"], m["fmax"], "%.1f" % (lat / m["fmax"]) if lat else "?"))
    zerados = [(nome, m["nao_lidos"]) for nome, m in guardado.items() if m.get("nao_lidos")]
    if zerados:
        texto += ["", "Arquivos de memória que o Quartus não leu (aviso crítico 127002): a memória ficou zerada, e a",
                  "área desses circuitos não vale.", ""]
        texto += ["- %s: %s" % (nome, ", ".join(f)) for nome, f in zerados]
    SAIDA.write_text("\n".join(texto) + "\n", encoding="utf-8", newline="\n")


def main():
    args = argparse.ArgumentParser(description="área e Fmax no Quartus")
    args.add_argument("pastas", nargs="*", default=PADRAO,
                      help="pastas de build/ (padrão: a CNN em série), ou sapho:CAMINHO de um processador compilado")
    args.add_argument("--periodo", type=float, default=10.0, help="período do relógio pedido, em ns (padrão: 10)")
    args.add_argument("--dispositivo", default=DISPOSITIVO, help="padrão: %s" % DISPOSITIVO)
    args.add_argument("--latencia", type=int, help="ciclos por inferência dos itens sapho:, medidos em outro lugar")
    a = args.parse_args()
    bin_quartus = acha_quartus()
    guardado = json.load(open(GUARDADO, encoding="utf-8")) if GUARDADO.exists() else {}
    nomes = [nome_de(item) for item in a.pastas]
    for item, nome in zip(a.pastas, nomes):
        medido = compila(item, a.periodo, a.dispositivo, bin_quartus)
        if "erro" not in medido:
            medido["latencia"] = a.latencia if item.startswith("sapho:") else latencia(nome)
        guardado[nome] = medido
        print("%-28s %s" % (nome, medido if "erro" in medido else
                            "%(alms)d ALMs, %(registros)d registros, %(dsps)d DSPs, %(m10k)d M10K, Fmax %(fmax).1f MHz, %(segundos)d s" % medido),
              flush=True)
        if medido.get("nao_lidos"):
            print("%-28s AVISO: o Quartus não leu %s (127002): memória zerada" % ("", ", ".join(medido["nao_lidos"])),
                  flush=True)
        json.dump(guardado, open(GUARDADO, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        escreve(guardado)
    print("escrito", mostra(SAIDA))
    return 1 if any("erro" in guardado[n] for n in nomes) else 0


if __name__ == "__main__":
    sys.exit(main())
