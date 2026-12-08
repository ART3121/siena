"""Compila no Quartus os circuitos do experimento do HITS e mede área e frequência máxima.

Uso, da raiz do projeto:

    python3 experiments/hits_online/hits_quartus.py [ITEM ...] [--periodo NS] [--relogio MHZ] [--macs M]
    python3 experiments/hits_online/hits_quartus.py --reler

ITEM (padrão: todos, nesta ordem):

  online    o arranjo A inteiro (hits_online.py): HITS, gatilho, fila, SAPHO e a
            NPU da tile_cnn em série, num relógio só. --periodo é o período
            pedido (padrão: 25 ns, os 40 MHz de que o arranjo precisa).
  frente    o começo do arranjo B (hits_stream.py), com os dois relógios: HITS
            e sample_scale a 40 MHz, cross_sample, e no relógio rápido
            (--relogio, padrão 200 MHz) a janela e a primeira camada do
            circuito de fluxo, inteira.
  camadaN   a camada N (1 a 5) do circuito de fluxo sozinha, no relógio rápido,
            atrás do registro que guarda a entrada dela (stream_window). O
            padrão compila as camadas 2 a 5; a 1 já está em `frente`.

Por que o arranjo B vai em pedaços: o circuito de fluxo da tile_cnn a 200 MHz
tem 4311 multiplicadores, e a maior Cyclone V tem 342 blocos DSP. Nenhuma
família do Quartus Prime Lite tem mais, então o circuito inteiro não passa
por ele. O que cabe é medido: a frente, com a travessia de relógio de
verdade, e cada camada. As camadas 2, 3 e 4 não cabem inteiras e vão com
menos faixas (FAIXAS): cada faixa é igual às da camada inteira (os mesmos NP
produtos por ciclo, a mesma árvore de soma, os mesmos ciclos por amostra),
com os primeiros filtros ou as primeiras saídas da camada. A frequência de
uma fatia deve ser lida como um teto para a da camada inteira, em que cada
registro de entrada e de controle alimenta mais faixas; a camada inteira não
foi medida.

Quantos produtos cabem nos 342 blocos depende do modo que o Quartus dá a cada
bloco (Fitter DSP Block Usage Summary). Um bloco da Cyclone V faz dois
produtos de até 18x18 ou um de até 27x27. Medido aqui: dois produtos somados
um ao outro, como os pares do primeiro nível da árvore de soma das camadas 2,
3 e 5, vão para um bloco só (Sum of two 18x18); um produto com mais de 18
bits num dos lados, como os 13x20 da camada 4, ocupa um bloco (Independent
27x27); e um produto sem par, como os da camada 1 (um produto por faixa),
fica sozinho num bloco enquanto há blocos de sobra. Por isso as fatias das
camadas 2 e 3 têm mais de 342 produtos e a da camada 4, não. --faixas compila
uma fatia de outro tamanho, com o nome terminado em _fN.

Cada fatia é uma rede de uma camada só, escrita em build/hits_quartus/ e
gerada por siena/dataflow_stream.py como qualquer outra; as entradas de teste
são as ativações que o modelo de referência dá na entrada daquela camada.
Antes de ir para o Quartus a fatia é simulada pelo testbench do siena
(stream_tb), que confere cada saída bit a bit.

Peças: o arranjo A vai na Cyclone V da DE10-Nano (5CSEBA6U23I7), onde o HITS
já roda. Os pedaços do arranjo B vão na maior Cyclone V, a do kit de
desenvolvimento Cyclone V GT da Altera (5CGTFD9E5F35C7). --dispositivo troca
a peça de todos os itens pedidos.

O Quartus é o de QUARTUS_ROOTDIR. O projeto de cada item é montado em
build/quartus/NOME/, com cópias dos fontes e das memórias (.hex, .mif) nos
mesmos caminhos relativos da pasta gerada, porque o $readmem usa caminhos a
partir da pasta do circuito. O resultado vai para results/hits_quartus.json e
.md, nesta pasta; os itens que não foram pedidos ficam como estavam. --reler
não compila nada: lê de novo os relatórios das compilações que ainda estão em
build/quartus/ e reescreve os dois arquivos.

O que é medido, e como (o mesmo de experiments/quartus.py, com duas
diferenças marcadas):

- O circuito é o topo, sem nada em volta. Todas as portas menos os relógios
  são pinos virtuais: ficam dentro da FPGA e não entram na conta de tempo. A
  frequência é a dos caminhos de registro a registro. Cada pino virtual gasta
  um LUT, que entra na área: pesa nos itens de saída larga (a frente tem 4032
  bits de saída).
- Diferença 1: o .sdc tem derive_clock_uncertainty, como o projeto do HITS.
  A frequência sai um pouco menor que sem ela.
- Diferença 2: a frequência de cada relógio é a "Restricted Fmax" do
  quartus_sta, a menor entre os modelos lentos: ela conta também o limite de
  largura de pulso dos blocos DSP e das memórias, que aparece nos relógios
  rápidos. Nos circuitos lentos é igual à Fmax.
- Em `frente` os dois relógios são declarados relacionados, sem exceção de
  tempo: saem do mesmo PLL, e a travessia (cross_sample) é conferida como um
  caminho síncrono comum, com o prazo de um período rápido. É essa
  conferência, de setup e de hold, que garante valid_dst a cada K ciclos
  exatos. O pior caminho da travessia em cada análise, entre os quatro
  modelos, vai na tabela.
- Uma semente só (a padrão do Quartus), sem pinos de verdade, sem placa.
- A memória de comandos da NPU (item online): o Quartus avisa que não leu o
  arquivo dela (aviso crítico 127002) e zera o que pôs em bloco de RAM. Para
  saber o que isso muda, um circuito à parte lê a mesma memória, com o mesmo
  ram.v e o mesmo .hex, em cada endereço fixo, com os dados em pinos: o
  quartus_map informa como presos em VCC ou GND os bits cujo valor conhece, e
  eles são comparados com o arquivo. O resultado vai na tabela.
- O que limita cada relógio: depois do quartus_sta, um roteiro Tcl pede a ele
  o pior caminho de cada registro de chegada a até 1 ns da pior folga, nos
  modelos lentos, e os caminhos são juntados por tipo (o módulo e o sinal de
  partida e de chegada, sem os índices).
"""
import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent.parent))      # the siena package
sys.path.insert(0, str(AQUI.parent))             # experiments/quartus.py
sys.path.insert(0, str(AQUI))
import hits_online as base  # noqa: E402
import hits_stream as fluxo  # noqa: E402
import quartus  # noqa: E402
from siena import simulate, tools, dataflow_stream as stream  # noqa: E402
from siena.flow import clear_output  # noqa: E402
from siena.paths import GERADO, QUARTUS, arquivos_do_projeto, mostra, projeto  # noqa: E402
from siena.reference import camada as passa_camada  # noqa: E402

SAIDA_MD = base.RESULTADOS / "hits_quartus.md"
SAIDA_JSON = base.RESULTADOS / "hits_quartus.json"
CORTES = GERADO / "hits_quartus"    # as redes de uma camada só
DE10_NANO = "5CSEBA6U23I7"          # a Cyclone V da DE10-Nano, onde o HITS já roda
MAIOR = "5CGTFD9E5F35C7"            # a maior Cyclone V, a do kit de desenvolvimento Cyclone V GT
FAIXAS = {2: 6, 3: 5, 4: 20}        # faixas das camadas que não cabem inteiras nos 342 blocos DSP de MAIOR
PADRAO = ["online", "frente", "camada2", "camada3", "camada4", "camada5"]
LIMITE = 3 * 3600                   # segundos por passo do Quartus
PASSOS = ("quartus_map", "quartus_fit", "quartus_sta")


def parametros(a, **mais):
    """os argumentos que gera() de hits_online.py e de hits_stream.py leem, com os padrões do experimento"""
    p = dict(macs=a.macs, ocupacao=a.ocupacao, orbitas=1, pedestal=30, limiar=20, fila=8, forma="fenics",
             relogio=a.relogio, multiplica="dsp", saida=None)
    p.update(mais)
    return argparse.Namespace(**p)


# ---------------------------------------------------------------- os circuitos

def gera_online(a):
    """o arranjo A inteiro, com o processador compilado pelo YANC"""
    destino, _, npu, previsto, commit = base.gera(parametros(a))
    fontes = arquivos_do_projeto(destino) + simulate.build_processors(destino)
    nome = "online_m%d" % npu["NM"] + ("" if a.periodo == 25 else "_%gns" % a.periodo)
    return nome, {"origem": destino, "fontes": fontes, "topo": projeto(destino)["top"], "sapho": True,
                  "relogios": {"clk": a.periodo}, "dispositivo": DE10_NANO,
                  "o_que": "arranjo A inteiro: HITS, gatilho, fila, SAPHO e NPU de %d MACs" % npu["NM"],
                  "extra": {"macs": npu["NM"], "ciclos_npu": previsto, "hits_commit": commit}}


def grava_rede(pasta, rede, camadas, entradas):
    """uma rede só com `camadas`, numa pasta de build/, no formato que siena/dataflow_stream.py lê"""
    pasta.mkdir(parents=True, exist_ok=True)
    corte = {k: v for k, v in rede.items() if k not in ("camadas", "jatos", "grupos", "saida_float")}
    corte.update(camadas=camadas, jatos=entradas)
    (pasta / "rede_fixa.json").write_text(json.dumps(corte) + "\n", encoding="utf-8")
    return pasta


def gera_frente(a, k):
    """hits_stream.py com a rede cortada depois da primeira camada: os dois relógios e a travessia"""
    rede = json.load(open(base.REDE / "rede_fixa.json", encoding="utf-8"))
    # a pasta se chama tile_cnn porque o topo de hits_stream.py instancia net_tile_cnn
    corte = grava_rede(CORTES / "frente" / "tile_cnn", rede, rede["camadas"][:1], rede["jatos"])
    inteira, base.REDE = base.REDE, corte
    try:
        destino, _, _, mult, plano, _, commit = fluxo.gera(
            parametros(a, saida=str(GERADO / ("hits_stream_k%d_frente" % k))))
    finally:
        base.REDE = inteira
    rapido = 1000.0 / a.relogio
    return "frente_k%d" % k, {
        "origem": destino, "fontes": arquivos_do_projeto(destino), "topo": projeto(destino)["top"],
        "relogios": {"clk40": 1000.0 / fluxo.TAXA_MHZ, "clk_f": rapido}, "dispositivo": MAIOR,
        "o_que": "frente do arranjo B: HITS e sample_scale a 40 MHz, cross_sample, janela e camada 1 inteira",
        "extra": {"K": k, "multiplicadores": mult, "plano": plano, "hits_commit": commit}}


def afina(c, faixas, nm):
    """a camada com menos saídas, para caber em `faixas` faixas com os mesmos grupos das `nm` da inteira"""
    grupos = stream.ceil_div(stream.jobs(c), nm)
    posicoes = c.get("posicoes", 1)
    saidas = faixas * grupos // posicoes            # filtros, numa conv1D
    assert saidas and stream.ceil_div(saidas * posicoes, faixas) == grupos, "não há fatia com %d faixas" % faixas
    vies = [v[:saidas] for v in c["vies"]] if c.get("vies_por_posicao") else c["vies"][:saidas]
    return dict(c, saidas=saidas, pesos=c["pesos"][:saidas], vies=vies)


def gera_camada(a, k, n):
    """a camada n do circuito de fluxo como uma rede de uma camada, inteira ou com menos faixas; simula"""
    rede = json.load(open(base.REDE / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    assert 1 <= n <= len(camadas), "a tile_cnn tem %d camadas" % len(camadas)
    c = camadas[n - 1]
    nm, np_ = stream.plan(camadas, k)[n - 1]
    faixas = min(nm, a.faixas or FAIXAS.get(n, nm))
    if faixas < nm:
        c = afina(c, faixas, nm)
    entradas = []                                   # o que a camada lê, nas janelas de teste da rede
    for v in rede["jatos"]:
        for antes in camadas[:n - 1]:
            v = passa_camada(v, antes)
        entradas.append(v)
    corte = grava_rede(CORTES / ("camada%d" % n) / ("tile_cnn_c%d" % n), rede, [c], entradas)
    destino = GERADO / ("hits_stream_k%d_camada%d" % (k, n))
    clear_output(destino)
    # a forma é a da camada na rede inteira (NP e os grupos), e não a que o planejador daria à fatia sozinha
    planejador, stream.plan = stream.plan, lambda camadas_, k_: [(faixas, np_)]
    try:
        destino, _, latencia = stream.write(corte, k, a.relogio, fluxo.TAXA_MHZ, "dsp", None, out=destino)
    finally:
        stream.plan = planejador
    motor, texto = simulate.simulate(destino)
    teste = re.search(r"stream_tb: (PASSED|FAILED)[^\n]*", texto)
    if not teste or teste.group(1) != "PASSED":
        print(texto[-3000:])
        raise SystemExit("a fatia da camada %d não passou no teste" % n)
    print("simulado   %s (%s)" % (teste.group(0), motor), flush=True)
    return "camada%d_k%d" % (n, k), {
        "origem": destino, "fontes": arquivos_do_projeto(destino), "topo": projeto(destino)["top"],
        "relogios": {"clk": 1000.0 / a.relogio}, "dispositivo": MAIOR,
        "o_que": "camada %d do circuito de fluxo (%s), %s" % (
            n, c["nome"], "inteira" if faixas == nm else "%d de %d faixas" % (faixas, nm)),
        "extra": {"K": k, "camada": c["nome"], "faixas": faixas, "faixas_da_camada": nm, "produtos_por_faixa": np_,
                  "multiplicadores": faixas * np_, "multiplicadores_da_camada": nm * np_,
                  "bits": [c["bits_entrada"], c["bits_peso"], c["bits_acc"]], "latencia": latencia,
                  "teste": teste.group(0)}}


# ---------------------------------------------------------------- o Quartus

def monta(nome, circuito, dispositivo):
    """escreve o projeto do Quartus em build/quartus/NOME e devolve a pasta"""
    pasta = QUARTUS / nome
    if pasta.exists():
        shutil.rmtree(pasta)
    origem = circuito["origem"]
    fontes = list(circuito["fontes"])
    memorias = sorted({f.relative_to(origem).as_posix() for padrao in ("**/*.hex", "**/*.mif", "pc_*_mem.txt")
                       for f in origem.glob(padrao) if simulate.BUILD not in f.relative_to(origem).parts})
    for f in fontes + memorias:
        (pasta / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origem / f, pasta / f)
    qsf = ['set_global_assignment -name FAMILY "Cyclone V"',
           "set_global_assignment -name DEVICE %s" % dispositivo,
           "set_global_assignment -name TOP_LEVEL_ENTITY %s" % circuito["topo"],
           "set_global_assignment -name PROJECT_OUTPUT_DIRECTORY saida",
           "set_global_assignment -name NUM_PARALLEL_PROCESSORS 4",
           "set_global_assignment -name SDC_FILE rede.sdc"]
    if circuito.get("sapho"):
        # a biblioteca do processador, do YANC: os módulos de sempre na lista e os outros achados pelo nome
        (pasta / "SAPHO").mkdir()
        for f in sorted((tools.yanc() / "SAPHO").glob("*.v")):
            shutil.copyfile(f, pasta / "SAPHO" / f.name)
        fontes = ["SAPHO/" + f for f in quartus.SAPHO] + fontes
        qsf.append("set_global_assignment -name SEARCH_PATH SAPHO")
    qsf += ["set_global_assignment -name VERILOG_FILE %s" % f for f in fontes]
    texto = (origem / (circuito["topo"] + ".v" if (origem / (circuito["topo"] + ".v")).exists() else "net.v")
             ).read_text(encoding="utf-8")
    topo, lista = quartus.portas(texto)
    assert topo == circuito["topo"], "o topo de %s é %s, não %s" % (mostra(origem), topo, circuito["topo"])
    relogios = circuito["relogios"]
    for r in relogios:
        assert (r, False) in lista, "o topo não tem a porta %s" % r
    qsf += ["set_instance_assignment -name VIRTUAL_PIN ON -to %s" % (p + "[*]" if barra else p)
            for p, barra in lista if p not in relogios]
    sdc = ["create_clock -name %s -period %.3f [get_ports %s]" % (r, p, r) for r, p in relogios.items()]
    sdc.append("derive_clock_uncertainty")
    (pasta / "rede.qpf").write_text('PROJECT_REVISION = "rede"\n', encoding="utf-8")
    (pasta / "rede.qsf").write_text("\n".join(qsf) + "\n", encoding="utf-8")
    (pasta / "rede.sdc").write_text("\n".join(sdc) + "\n", encoding="utf-8")
    return pasta


def tabelas(texto, titulo):
    """as tabelas de um relatório do Quartus cujo título casa com `titulo`: (o que casou, linhas de campos)"""
    achadas = []
    for m in re.finditer(r"; (%s)\s*;\n\+[-+]+\+\n;[^\n]*\n\+[-+]+\+\n((?:;[^\n]*\n)+)" % titulo, texto):
        achadas.append((m.group(1), [[c.strip() for c in linha.strip(";").split(";")]
                                     for linha in m.group(2).splitlines()]))
    return achadas


def entidades(rpt):
    """o topo e os nós logo abaixo dele em "Fitter Resource Utilization by Entity": de cada um, os ALMs
    (com os próprios do nó entre parênteses no relatório, que no topo são os dos pinos virtuais), os
    registros, os M10K e os blocos DSP"""
    m = re.search(r"; Fitter Resource Utilization by Entity\s*;\n\+[-+]+\+\n;([^\n]*)\n\+[-+]+\+\n((?:;[^\n]*\n)+)", rpt)
    if not m:
        return {}
    cabecalho = [c.strip() for c in m.group(1).rstrip().rstrip(";").split(";")]
    coluna = {chave: cabecalho.index(nome) for chave, nome in (
        ("alms", "ALMs needed [=A-B+C]"), ("registros", "Dedicated Logic Registers"), ("m10k", "M10Ks"),
        ("dsps", "DSP Blocks"))}
    nos = {}
    for linha in m.group(2).splitlines():
        campos = linha[1:].rstrip().rstrip(";").split(";")
        nivel = (len(campos[0]) - len(campos[0].lstrip()) - 1) // 3
        if nivel > 1:
            continue
        no = {chave: float(campos[i].split()[0]) for chave, i in coluna.items()}
        no["alms_proprios"] = float(campos[coluna["alms"]].split()[1].strip("()"))
        nos["topo" if nivel == 0 else campos[0].strip().strip("|")] = no
    return nos


def le_relatorios(pasta, relogios):
    """área e, por relógio, a frequência máxima e as folgas, dos relatórios do Quartus"""
    fit = (pasta / "saida" / "rede.fit.summary").read_text(encoding="utf-8", errors="replace")

    def conta(rotulo):
        m = re.search(rotulo + r"\s*:\s*([\d,.]+)(?:\s*/\s*([\d,.]+))?", fit)
        return [quartus.numero(m.group(1)), quartus.numero(m.group(2)) if m.group(2) else None]

    r = {"alms": conta(r"Logic utilization \(in ALMs\)"), "registros": conta("Total registers")[0],
         "bits_memoria": conta("Total block memory bits")[0], "m10k": conta("Total RAM Blocks"),
         "dsps": conta("Total DSP Blocks")}
    rpt = (pasta / "saida" / "rede.fit.rpt").read_text(encoding="utf-8", errors="replace")
    modos = tabelas(rpt, "Fitter DSP Block Usage Summary")
    r["dsp_modos"] = {c[0]: int(c[1]) for c in modos[0][1] if len(c) >= 2 and c[0] and c[1].isdigit()} if modos else {}
    r["entidades"] = entidades(rpt)

    sta = (pasta / "saida" / "rede.sta.rpt").read_text(encoding="utf-8", errors="replace")
    fmax = {n: {} for n in relogios}
    for modelo, linhas in tabelas(sta, r"Slow [^;\n]*? Model Fmax Summary"):
        for c in linhas:
            if len(c) >= 3 and c[2] in fmax:
                fmax[c[2]][modelo.replace(" Model Fmax Summary", "")] = {
                    "fmax": float(c[0].split()[0]), "restrita": float(c[1].split()[0])}
    for n in relogios:
        assert fmax[n], "não achei a Fmax do relógio %s em rede.sta.rpt" % n
    r["fmax"] = {n: min(v["restrita"] for v in m.values()) for n, m in fmax.items()}
    r["fmax_sem_restricao"] = {n: min(v["fmax"] for v in m.values()) for n, m in fmax.items()}
    r["fmax_por_modelo"] = fmax
    for chave, tipo in (("folga_setup", "Setup"), ("folga_hold", "Hold")):
        folga = {}
        for _, linhas in tabelas(sta, r"(?:Slow|Fast) [^;\n]*? Model %s Summary" % tipo):
            for c in linhas:
                if len(c) >= 2 and c[0] in relogios:
                    folga[c[0]] = min(folga.get(c[0], float(c[1])), float(c[1]))
        r[chave] = folga
    return r


def criticos(pasta):
    """os avisos críticos dos três passos, por código do Quartus"""
    conta = {}
    for passo in PASSOS:
        log = pasta / (passo + ".log")
        texto = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        for codigo in re.findall(r"(?m)^Critical Warning \((\d+)\)", texto):
            conta[codigo] = conta.get(codigo, 0) + 1
    return dict(sorted(conta.items()))


def mede(pasta, relogios):
    """o que os relatórios e os logs de uma compilação terminada dizem"""
    medido = le_relatorios(pasta, relogios)
    mapa = (pasta / "quartus_map.log").read_text(encoding="utf-8", errors="replace")
    medido.update(avisos_readmem=len(re.findall(r"(?i)warning.*readmem", mapa)), criticos=criticos(pasta))
    return medido


TCL_CAMINHOS = """project_open rede
create_timing_netlist
read_sdc
update_timing_netlist
foreach modelo [get_available_operating_conditions] {
    if {![string match "*slow*" $modelo]} { continue }
    set_operating_conditions $modelo
    update_timing_netlist
%s}
project_close
"""
MARGEM = 1.0                        # ns: os caminhos a até isto da pior folga entram na conta do que limita


def tipo(no):
    """o nó de um caminho sem o que o distingue dos iguais a ele: os dois últimos nomes, sem índices, sem
    cópias e sem os níveis que o Quartus cria para uma memória inferida"""
    no = re.sub(r"~(_Duplicate_\d+|DUPLICATE)+", "", no)
    nomes = [n for n in no.split("|") if not n.startswith("altsyncram")]
    return re.sub(r"\d+", "*", re.sub(r"ram_block\d+a\d+", "ram_block*", "|".join(nomes[-2:])))


def limites(pasta, bin_quartus, folgas):
    """por relógio de chegada, os tipos de caminho a até MARGEM da pior folga de setup: a pior folga, o
    atraso dela e quantos registros de chegada têm um caminho assim"""
    pedidos = "".join('    puts "=== %s"\n    report_timing -setup -to_clock %s -npaths 30000 -nworst 1 '
                      '-less_than_slack %.3f -detail summary -stdout\n' % (r, r, f + MARGEM)
                      for r, f in folgas.items())
    (pasta / "caminhos.tcl").write_text(TCL_CAMINHOS % pedidos, encoding="utf-8")
    exe = ".exe" if sys.platform == "win32" else ""
    r = subprocess.run([str(bin_quartus / ("quartus_sta" + exe)), "-t", "caminhos.tcl"], cwd=pasta,
                       capture_output=True, encoding="utf-8", errors="replace", timeout=LIMITE)
    (pasta / "caminhos.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        return None
    achados = {}
    for bloco in r.stdout.split("=== ")[1:]:
        relogio = bloco.split("\n")[0].strip()
        for folga, de, para, atraso in re.findall(
                r"Slack\s+: (-?[\d.]+)[^\n]*\n[^\n]*From Node\s+: ([^\n]+)\n[^\n]*To Node\s+: ([^\n]+)\n"
                r"(?:[^\n]*\n){4}[^\n]*Data Delay\s+: ([\d.]+)", bloco):
            grupo = achados.setdefault((relogio, tipo(de.strip()), tipo(para.strip())),
                                       {"folga": float(folga), "atraso": float(atraso), "chegadas": set()})
            if float(folga) < grupo["folga"]:
                grupo.update(folga=float(folga), atraso=float(atraso))
            grupo["chegadas"].add(para.strip())
    return [{"relogio": r_, "de": de, "para": para, "folga": g["folga"], "atraso": g["atraso"],
             "chegadas": len(g["chegadas"])}
            for (r_, de, para), g in sorted(achados.items(), key=lambda par: (par[0][0], par[1]["folga"]))]


TCL_TRAVESSIA = """project_open rede
create_timing_netlist
read_sdc
update_timing_netlist
foreach modelo [get_available_operating_conditions] {
    set_operating_conditions $modelo
    update_timing_netlist
%s}
project_close
"""


def travessias(pasta, bin_quartus, relogios):
    """os caminhos que saem de um relógio e chegam em outro: por par de relógios e por análise (setup e
    hold), o pior entre todos os modelos. None quando o circuito tem um relógio só"""
    pares = [(a, b) for a in relogios for b in relogios if a != b]
    if not pares:
        return None
    pedidos = "".join('    puts "=== %s %s %s $modelo"\n    report_timing -%s -from_clock %s -to_clock %s -npaths 1 '
                      '-detail summary -stdout\n' % (a, b, analise, analise, a, b)
                      for a, b in pares for analise in ("setup", "hold"))
    (pasta / "travessia.tcl").write_text(TCL_TRAVESSIA % pedidos, encoding="utf-8")
    exe = ".exe" if sys.platform == "win32" else ""
    r = subprocess.run([str(bin_quartus / ("quartus_sta" + exe)), "-t", "travessia.tcl"], cwd=pasta,
                       capture_output=True, encoding="utf-8", errors="replace", timeout=LIMITE)
    (pasta / "travessia.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        return None
    piores = {}
    for bloco in r.stdout.split("=== ")[1:]:
        a, b, analise, modelo = bloco.split("\n")[0].split()
        m = re.search(r"Slack\s+: (-?[\d.]+)[^\n]*\n[^\n]*From Node\s+: ([^\n]+)\n[^\n]*To Node\s+: ([^\n]+)\n"
                      r"(?:[^\n]*\n){2}[^\n]*Relationship\s+: (-?[\d.]+)", bloco)
        if not m:
            continue                # nenhum caminho deste relógio para aquele
        achado = dict(de=a, para=b, analise=analise, folga=float(m.group(1)), partida=m.group(2).strip(),
                      chegada=m.group(3).strip(), relacao=float(m.group(4)), modelo=modelo)
        if (a, b, analise) not in piores or achado["folga"] < piores[(a, b, analise)]["folga"]:
            piores[(a, b, analise)] = achado
    return list(piores.values())


CONFERE = """// Written by experiments/hits_online/hits_quartus.py: the command memory of the NPU, with no write,
// read at each of its addresses. Quartus reports every pin whose value it knows as stuck at VCC or GND.
module confere (
    input                clk,
    output [%(d)d*%(w)d-1:0] rd
);
    genvar a;
    generate
        for (a = 0; a < %(d)d; a = a + 1) begin : g_a
            ram #(
                .WIDTH(%(w)d),
                .DEPTH(%(d)d),
                .INIT_FILE("%(arquivo)s")
            ) u (
                .clk(clk),
                .we(1'b0),
                .waddr(%(ab)d'd0),
                .wdata(%(w)d'd0),
                .raddr(a[%(ab)d-1:0]),
                .rdata(rd[a*%(w)d +: %(w)d])
            );
        end
    endgenerate
endmodule
"""


def confere_comandos(pasta, dispositivo, bin_quartus):
    """o conteúdo que o Quartus dá à memória de comandos da NPU do projeto em `pasta`, contra o .hex dela;
    None quando o circuito não tem essa memória"""
    achado = None
    for npu in sorted(pasta.rglob("npu.v")):
        achado = re.search(r'ram #\(\s*\.WIDTH\((\d+)\),\s*\.DEPTH\((\d+)\),\s*\.INIT_FILE\("([^"]+)"\)\s*\) u_commands',
                           npu.read_text(encoding="utf-8"))
        if achado:
            break
    if not achado:
        return None
    w, d, arquivo = int(achado.group(1)), int(achado.group(2)), achado.group(3)
    palavras = [int(l, 16) for l in (pasta / arquivo).read_text(encoding="utf-8").split()]
    palavras += [0] * (d - len(palavras))
    aqui = pasta / "confere_comandos"
    if aqui.exists():
        shutil.rmtree(aqui)
    (aqui / arquivo).parent.mkdir(parents=True)
    shutil.copyfile(pasta / arquivo, aqui / arquivo)
    shutil.copyfile(next(pasta.rglob("ram.v")), aqui / "ram.v")
    (aqui / "confere.v").write_text(CONFERE % dict(w=w, d=d, ab=max(1, (d - 1).bit_length()), arquivo=arquivo),
                                    encoding="utf-8")
    (aqui / "rede.qpf").write_text('PROJECT_REVISION = "rede"\n', encoding="utf-8")
    (aqui / "rede.qsf").write_text("\n".join([
        'set_global_assignment -name FAMILY "Cyclone V"', "set_global_assignment -name DEVICE %s" % dispositivo,
        "set_global_assignment -name TOP_LEVEL_ENTITY confere", "set_global_assignment -name PROJECT_OUTPUT_DIRECTORY saida",
        "set_global_assignment -name VERILOG_FILE confere.v", "set_global_assignment -name VERILOG_FILE ram.v"]) + "\n",
        encoding="utf-8")
    exe = ".exe" if sys.platform == "win32" else ""
    r = subprocess.run([str(bin_quartus / ("quartus_map" + exe)), "rede"], cwd=aqui, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=LIMITE)
    (aqui / "quartus_map.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        return {"erro": "quartus_map: código %d" % r.returncode}
    presos = {int(i): valor == "VCC" for i, valor in re.findall(r'Pin "rd\[(\d+)\]" is stuck at (VCC|GND)', r.stdout)}
    nulas = [b for b in range(w) if not any(p_ >> b & 1 for p_ in palavras)]
    largura = re.search(r"Inferred altsyncram megafunction[^\n]*\n(?:[^\n]*\n){0,3}?[^\n]*Parameter WIDTH_A set to (\d+)", r.stdout)
    return {"arquivo": arquivo, "bits": w, "palavras": d, "colunas_nulas": len(nulas),
            "colunas_em_ram": int(largura.group(1)) if largura else 0,
            "avisos_127002": len(re.findall(r"Critical Warning \(127002\)", r.stdout)),
            "bits_em_logica": len(presos),
            "iguais": sum(1 for i, um in presos.items() if um == bool(palavras[i // w] >> (i % w) & 1)),
            "diferentes": sum(1 for i, um in presos.items() if um != bool(palavras[i // w] >> (i % w) & 1)),
            # os bits de que o Quartus não informa o valor têm que ser só os das colunas nulas, que foram para a RAM
            "sem_valor_fora_das_colunas_nulas": sum(1 for i in range(w * d) if i not in presos and i % w not in nulas)}


def compila(nome, circuito, dispositivo, bin_quartus):
    pasta = monta(nome, circuito, dispositivo)
    exe = ".exe" if sys.platform == "win32" else ""
    inicio = time.time()
    repetidos = []
    for passo in PASSOS:
        for tentativa in (1, 2):
            r = subprocess.run([str(bin_quartus / (passo + exe)), "rede"], cwd=pasta, capture_output=True,
                               encoding="utf-8", errors="replace", timeout=LIMITE)
            (pasta / (passo + ".log")).write_text(r.stdout + r.stderr, encoding="utf-8")
            erros = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("Error")]
            # o Quartus às vezes cai sem mensagem de erro (violação de acesso no fitter): uma segunda vez
            if not r.returncode or erros or tentativa == 2:
                break
            repetidos.append(passo)
        if r.returncode:
            return {"erro": "%s: %s" % (passo, erros[0][:300] if erros else "código %d" % r.returncode)}
    medido = mede(pasta, circuito["relogios"])
    medido.update(o_que=circuito["o_que"], topo=circuito["topo"], dispositivo=dispositivo,
                  periodos=circuito["relogios"], segundos=round(time.time() - inicio), repetidos=repetidos,
                  limites=limites(pasta, bin_quartus, medido["folga_setup"]),
                  travessias=travessias(pasta, bin_quartus, circuito["relogios"]),
                  memoria_comandos=confere_comandos(pasta, dispositivo, bin_quartus))
    medido.update(circuito["extra"])
    return medido


# ---------------------------------------------------------------- relatório

TIPOS = 5                           # tipos de caminho por relógio na tabela do que limita
CRITICOS = {
    "127002": "o Quartus não lê o .hex do $readmemh como arquivo de memória dele e zera a parte da memória de "
              "comandos da NPU que pôs em bloco de RAM. Sem efeito no conteúdo: ver a seção da memória de comandos",
    "127005": "o arquivo de memória tem menos palavras que a memória (a ROM de pesos de uma camada de fluxo tem "
              "E palavras; a memória de instruções do SAPHO, as do programa): o resto fica em zero e não é lido",
    "169085": "os relógios não têm pino escolhido: não há placa",
    "332148": "o período pedido não foi atingido: é a folga negativa da tabela",
}


def nos_do_circuito(m):
    """(nó, valores) de "Fitter Resource Utilization by Entity", o topo por último com os ALMs dele mesmo"""
    nos = m.get("entidades", {})
    linhas = [(n, v) for n, v in nos.items() if n != "topo"]
    if "topo" in nos:
        linhas.append(("pinos virtuais (o topo)", dict(alms=nos["topo"]["alms_proprios"], registros=0, dsps=0, m10k=0)))
    return linhas


def camadas_inteiras(guardado):
    """por K, a conta de cada camada do circuito de fluxo inteira a partir do pedaço medido: os números
    do nó da camada vezes (faixas da camada / faixas medidas). A camada 1 vem inteira, de `frente`."""
    contas = {}
    for nome, m in guardado.items():
        if "erro" in m or "K" not in m or re.search(r"_f\d+$", nome):
            continue
        nos = m.get("entidades", {})
        if nome.startswith("frente") and "net_tile_cnn:u_net" in nos:
            n, no, medidas, todas, produtos = 1, nos["net_tile_cnn:u_net"], None, None, m["multiplicadores"]
        elif nome.startswith("camada") and "stream_layer:u_layer1" in nos:
            n, no = int(nome[6]), nos["stream_layer:u_layer1"]
            medidas, todas, produtos = m["faixas"], m["faixas_da_camada"], m["multiplicadores_da_camada"]
        else:
            continue
        escala = 1.0 if medidas is None else todas / medidas
        contas.setdefault(m["K"], {})[n] = dict(
            de=nome, medidas=medidas, todas=todas, produtos=produtos, escala=escala,
            alms=no["alms"] * escala, registros=no["registros"] * escala, dsps=no["dsps"] * escala,
            fmax=min(m["fmax"][r] for r in m["fmax"] if r != "clk40"))
    return contas


def escreve(guardado):
    def de(par):
        return "%d de %d" % tuple(par) if par[1] else "%d" % par[0]

    def no(nome):
        return "`%s`" % nome.replace("|", "\\|")         # a barra é a divisão de colunas da tabela

    def por_relogio(m, valores, forma):
        rel = [n for n in m["periodos"] if n in valores]
        return " / ".join(("%s " + forma) % (n, valores[n]) if len(m["periodos"]) > 1 else forma % valores[n]
                          for n in rel)

    certos = {nome: m for nome, m in guardado.items() if "erro" not in m}
    texto = ["# Os circuitos do experimento do HITS no Quartus", "",
             "Escrito por experiments/hits_online/hits_quartus.py: quartus_map, quartus_fit e quartus_sta, com o",
             "topo sozinho e as portas em pinos virtuais. A frequência é a Restricted Fmax do quartus_sta, a menor",
             "entre os modelos lentos, com uma semente e cada relógio restrito ao período da coluna. As folgas são",
             "as piores entre todos os modelos, no período pedido.", "",
             "| circuito | o que é | peça | período pedido (ns) | ALMs | registros | blocos DSP | M10K "
             "| bits de memória | Fmax (MHz) | folga de setup (ns) | folga de hold (ns) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for nome, m in guardado.items():
        if "erro" in m:
            texto.append("| %s | %s | | | erro: %s | | | | | | | |" % (nome, m.get("o_que", ""), m["erro"]))
            continue
        texto.append("| %s | %s | %s | %s | %s | %d | %s | %s | %d | %s | %s | %s |" % (
            nome, m["o_que"], m["dispositivo"], por_relogio(m, m["periodos"], "%g"),
            de(m["alms"]), m["registros"], de(m["dsps"]), de(m["m10k"]), m["bits_memoria"],
            por_relogio(m, m["fmax"], "%.1f"), por_relogio(m, m["folga_setup"], "%+.2f"),
            por_relogio(m, m["folga_hold"], "%+.2f")))

    texto += ["", "## Por bloco do circuito", "",
              "Os nós logo abaixo do topo, de Fitter Resource Utilization by Entity (ALMs needed). Os pinos",
              "virtuais são os ALMs do próprio topo: cada porta virtual gasta um LUT, que não existe quando o",
              "circuito está ligado a outro. A soma difere um pouco dos ALMs da tabela de cima, que são os do",
              "resumo do fitter.", "",
              "| circuito | nó | ALMs | registros | blocos DSP | M10K |", "|---|---|---|---|---|---|"]
    for nome, m in certos.items():
        for bloco, v in nos_do_circuito(m):
            texto.append("| %s | %s | %.0f | %d | %d | %d |" % (nome, bloco, v["alms"], v["registros"], v["dsps"], v["m10k"]))

    texto += ["", "## Blocos DSP", "",
              "Os modos são os de Fitter DSP Block Usage Summary. Um bloco da Cyclone V faz dois produtos de até",
              "18x18 ou um de até 27x27. Dois produtos somados um ao outro vão para um bloco só (Sum of two",
              "18x18); um produto sem par fica sozinho no bloco enquanto há blocos de sobra (Two Independent",
              "18x18 com um produto só).", "",
              "| circuito | produtos | blocos | modos dos blocos |", "|---|---|---|---|"]
    for nome, m in certos.items():
        modos = m.get("dsp_modos", {})
        produtos = sum(v for k, v in modos.items() if "Multiplier" in k)
        texto.append("| %s | %d | %d | %s |" % (nome, produtos, m["dsps"][0], ", ".join(
            "%d %s" % (v, k) for k, v in modos.items() if "Multiplier" not in k and not k.startswith("Total"))))

    for k, camadas in sorted(camadas_inteiras(guardado).items()):
        texto += ["", "## O circuito de fluxo inteiro a K = %d, pela conta" % k, "",
                  "Dedução, não medida. Cada linha é o nó da camada no pedaço compilado (stream_layer; na camada 1,",
                  "net_tile_cnn da frente, com a janela) vezes as faixas da camada sobre as faixas medidas. A",
                  "frequência é a do pedaço, um teto para a camada inteira. Nenhuma peça da família compilada tem",
                  "os blocos DSP da soma.", "",
                  "| camada | medido em | faixas medidas | faixas da camada | produtos da camada | ALMs | registros "
                  "| blocos DSP | Fmax do pedaço (MHz) |", "|---|---|---|---|---|---|---|---|---|"]
        for n, c in sorted(camadas.items()):
            texto.append("| %d | %s | %s | %s | %d | %.0f | %.0f | %.0f | %.1f |" % (
                n, c["de"], c["medidas"] or "todas", c["todas"] or "", c["produtos"], c["alms"], c["registros"],
                c["dsps"], c["fmax"]))
        if len(camadas) > 1:
            texto.append("| %s | | | | %d | %.0f | %.0f | %.0f | %.1f |" % (
                "soma das camadas " + ", ".join(str(n) for n in sorted(camadas)),
                sum(c["produtos"] for c in camadas.values()), sum(c["alms"] for c in camadas.values()),
                sum(c["registros"] for c in camadas.values()), sum(c["dsps"] for c in camadas.values()),
                min(c["fmax"] for c in camadas.values())))

    texto += ["", "## O que limita cada relógio", "",
              "Os tipos de caminho a até %g ns da pior folga de setup de cada relógio de chegada, nos modelos" % MARGEM,
              "lentos, do pior para o melhor (no máximo %d por relógio). O atraso é o dos dados no pior caminho" % TIPOS,
              "do tipo; registros de chegada são os que têm um caminho assim. Os nomes são os do quartus_sta,",
              "com * no lugar dos índices: os dois últimos níveis da hierarquia. Um nome com ~ é de um registro",
              "que o Quartus pôs dentro de um bloco DSP ou de uma memória em bloco.", "",
              "| circuito | relógio | de | até | pior folga (ns) | atraso (ns) | registros de chegada |",
              "|---|---|---|---|---|---|---|"]
    for nome, m in certos.items():
        vistos = {}
        for c in m.get("limites") or []:
            vistos[c["relogio"]] = vistos.get(c["relogio"], 0) + 1
            if vistos[c["relogio"]] <= TIPOS:
                texto.append("| %s | %s | %s | %s | %+.2f | %.2f | %d |" % (
                    nome, c["relogio"], no(c["de"]), no(c["para"]), c["folga"], c["atraso"], c["chegadas"]))

    com_travessia = {nome: m["travessias"] for nome, m in certos.items() if m.get("travessias")}
    if com_travessia:
        texto += ["", "## A travessia entre os relógios", "",
                  "Os caminhos que saem de um relógio e chegam em outro. Os relógios são declarados relacionados e",
                  "não há exceção de tempo, então o quartus_sta confere a travessia como um caminho síncrono. O pior",
                  "caminho de cada análise entre os quatro modelos; a relação é o prazo que o caminho recebeu.", "",
                  "| circuito | de | para | análise | pior folga (ns) | relação (ns) | partida | chegada | modelo |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for nome, lista in com_travessia.items():
            for c in lista:
                texto.append("| %s | %s | %s | %s | %+.2f | %g | %s | %s | %s |" % (
                    nome, c["de"], c["para"], c["analise"], c["folga"], c["relacao"], no(c["partida"]),
                    no(c["chegada"]), c["modelo"]))

    com_memoria = {nome: m["memoria_comandos"] for nome, m in certos.items()
                   if m.get("memoria_comandos") and "erro" not in m["memoria_comandos"]}
    if com_memoria:
        texto += ["", "## A memória de comandos da NPU", "",
                  "O aviso crítico 127002 diz que o Quartus não leu o .hex da memória de comandos e a zerou. Ele",
                  "põe em bloco de RAM só as colunas de bits que valem zero em todas as palavras do arquivo, e é",
                  "essa parte que ele zera; as outras colunas ficam em lógica. Conferido num circuito à parte, que",
                  "lê a mesma memória em cada endereço com os dados em pinos: os bits em lógica são os que o",
                  "quartus_map informa como presos em VCC ou GND.", "",
                  "| circuito | arquivo | palavras x bits | colunas nulas no arquivo | colunas em RAM | bits em lógica "
                  "| iguais ao arquivo | diferentes | sem valor fora das colunas nulas |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for nome, c in com_memoria.items():
            texto.append("| %s | %s | %d x %d | %d | %d | %d | %d | %d | %d |" % (
                nome, c["arquivo"], c["palavras"], c["bits"], c["colunas_nulas"], c["colunas_em_ram"],
                c["bits_em_logica"], c["iguais"], c["diferentes"], c["sem_valor_fora_das_colunas_nulas"]))

    texto += ["", "## Avisos críticos do Quartus", "",
              "| código | o que é | circuitos |", "|---|---|---|"]
    codigos = sorted({c for m in certos.values() for c in m.get("criticos", {})})
    for codigo in codigos:
        texto.append("| %s | %s | %s |" % (codigo, CRITICOS.get(codigo, "não classificado: ver o log"), ", ".join(
            nome for nome, m in certos.items() if codigo in m.get("criticos", {}))))
    SAIDA_MD.write_text("\n".join(texto) + "\n", encoding="utf-8", newline="\n")


def grava(guardado):
    base.RESULTADOS.mkdir(exist_ok=True)
    # o arranjo A, a frente do B e as camadas, e não a ordem em que foram compilados
    for nome in sorted(guardado, key=lambda n: (not n.startswith("online"), not n.startswith("frente"), n)):
        guardado[nome] = guardado.pop(nome)
    SAIDA_JSON.write_text(json.dumps(guardado, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    escreve(guardado)


def rele():
    """os relatórios das compilações guardadas que ainda estão em build/quartus, lidos de novo"""
    guardado = json.loads(SAIDA_JSON.read_text(encoding="utf-8")) if SAIDA_JSON.exists() else {}
    try:
        bin_quartus = quartus.acha_quartus()
    except AssertionError:
        bin_quartus = None          # sem Quartus só os relatórios são relidos
    for nome, m in guardado.items():
        pasta = QUARTUS / nome
        if "erro" in m or not (pasta / "saida" / "rede.sta.rpt").exists():
            print("%-18s sem relatórios em %s: fica como estava" % (nome, mostra(pasta)))
            continue
        m.update(mede(pasta, m["periodos"]))
        if bin_quartus and (pasta / "db").is_dir():
            m["limites"] = limites(pasta, bin_quartus, m["folga_setup"])
            m["travessias"] = travessias(pasta, bin_quartus, m["periodos"])
            m["memoria_comandos"] = confere_comandos(pasta, m["dispositivo"], bin_quartus)
        print("%-18s relido" % nome, flush=True)
    grava(guardado)
    print("escrito", mostra(SAIDA_MD))
    return 0


def main():
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("itens", nargs="*", default=PADRAO, help="online, frente, camada1 a camada5 (padrão: %s)"
                      % " ".join(PADRAO))
    args.add_argument("--periodo", type=float, default=25.0, help="online: o período pedido, em ns (padrão: 25)")
    args.add_argument("--relogio", type=int, default=200,
                      help="frente e camadas: o relógio rápido em MHz, múltiplo de 40 (padrão: 200)")
    args.add_argument("--macs", type=int, default=16, help="online: MACs da NPU (padrão: 16)")
    args.add_argument("--faixas", type=int, default=None, help="camadas: faixas da fatia (padrão: as de FAIXAS)")
    args.add_argument("--ocupacao", type=int, default=33, help="ocupação do HITS, em 1/65536 dos cruzamentos cheios")
    args.add_argument("--dispositivo", default=None, help="a peça de todos os itens (padrão: %s no online, %s nos "
                      "outros)" % (DE10_NANO, MAIOR))
    args.add_argument("--reler", action="store_true", help="não compila: lê de novo os relatórios que estão em "
                      "build/quartus/ e reescreve o resultado")
    a = args.parse_args()
    if a.reler:
        return rele()
    assert a.relogio % fluxo.TAXA_MHZ == 0, "--relogio tem que ser múltiplo de %d MHz" % fluxo.TAXA_MHZ
    k = a.relogio // fluxo.TAXA_MHZ
    bin_quartus = quartus.acha_quartus()
    guardado = json.loads(SAIDA_JSON.read_text(encoding="utf-8")) if SAIDA_JSON.exists() else {}
    nomes = []
    for item in a.itens:
        if item == "online":
            nome, circuito = gera_online(a)
        elif item == "frente":
            nome, circuito = gera_frente(a, k)
        elif re.fullmatch(r"camada\d", item):
            nome, circuito = gera_camada(a, k, int(item[6:]))
        else:
            raise SystemExit("item desconhecido: %s" % item)
        if a.faixas and item.startswith("camada"):
            nome += "_f%d" % circuito["extra"]["faixas"]
        print("gerado     %s: %s, em %s" % (nome, circuito["o_que"], mostra(circuito["origem"])), flush=True)
        medido = compila(nome, circuito, a.dispositivo or circuito["dispositivo"], bin_quartus)
        guardado[nome] = medido
        nomes.append(nome)
        if "erro" in medido:
            print("%-18s %s" % (nome, medido["erro"]), flush=True)
        else:
            print("%-18s %d ALMs, %d registros, %d DSPs, %d M10K, Fmax %s MHz, %d s" % (
                nome, medido["alms"][0], medido["registros"], medido["dsps"][0], medido["m10k"][0],
                ", ".join("%s %.1f" % par for par in medido["fmax"].items()), medido["segundos"]), flush=True)
        grava(guardado)
    print("escrito", mostra(SAIDA_MD))
    return 1 if any("erro" in guardado[n] for n in nomes) else 0


if __name__ == "__main__":
    sys.exit(main())
