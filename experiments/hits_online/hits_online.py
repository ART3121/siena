"""O HITS alimentando um SAPHO com a NPU da CNN de referência: reconstrução online, em simulação.

Uso, da raiz do projeto:

    python3 experiments/hits_online/hits_online.py [--ocupacao N] [--orbitas N] [--macs M] ...

Monta e simula, num circuito só e num relógio só (um ciclo por cruzamento de
pacotes, 40 MHz), a cadeia:

  hits         o simulador de pulsos do grupo (github.com/nipscernlab/hits),
               com o barramento de configuração parado: ocupação e pedestal
               são os valores de partida
  win_select   tira o pedestal, guarda as 7 últimas amostras do ADC na escala
               de entrada da rede e marca a janela cujo centro é um máximo
               local acima do limiar (o gatilho)
  win_fifo     fila de janelas: o gatilho pode oferecer uma por ciclo, o
               processador leva centenas de ciclos por janela; com a fila
               cheia a janela se perde
  win_link     entrega as 7 palavras da janela mais antiga no link 1 do SAPHO
  SAPHO        o programa só repassa: toma_sync(0, cade_sync(1)) sete vezes e
               out(0, cade_sync(0)); o YANC e o processador ficam como são
  link_sapho   o adaptador do link 0 para a NPU (hardware/modules/sys/)
  net          a tile_cnn em série com M MACs, de siena/npu_fixed.py

O HITS vem de SIENA_HITS ou, sem ela, de local/vendor/hits (um clone, fora do
git). A pasta gerada (build/hits_online_mM, ou --saida) tem siena.json como
as outras do siena e se simula sozinha: os fontes e os .mif do HITS são
copiados para hits/, os módulos novos (experiments/hits_online/rtl/) para
win/.

O testbench grava, por cruzamento, o acerto, a energia verdadeira, o pulso
sem ruído e a amostra do ADC (bc.txt), cada janela que o gatilho ofereceu,
aceita ou perdida (janelas.txt), e cada saída do processador (saidas.txt).
Depois, este script:

  1. confere as saídas, bit a bit, contra o modelo de referência
     (siena/reference.py) aplicado às janelas que entraram na fila;
  2. mede a forma do pulso do HITS e o atraso do acerto até o pico;
  3. compara a amplitude da CNN com a energia verdadeira do HITS e com dois
     estimadores simples (a amostra central e o ajuste linear à forma do
     pulso do HITS), nas janelas processadas e, pelo mesmo modelo de
     referência, em todas as janelas que o gatilho ofereceu;
  4. conta o tempo morto: janelas oferecidas, aceitas, perdidas e
     processadas, e os ciclos por janela.

Grava experiments/hits_online/results/hits_online.md e .json, uma linha
por rodada (a rodada de mesmo nome é substituída). A forma de fluxo, sem o
SAPHO, é hits_stream.py, nesta pasta.
"""
import argparse
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent.parent))      # the siena package
from siena import npu_compiler, npu_fixed, simulate  # noqa: E402
from siena.flow import clear_output  # noqa: E402
from siena.paths import RAIZ, REDES, GERADO, pasta_saida, registra_processador, fecha_projeto, mostra, grava_marca, le_marca  # noqa: E402
from siena.reference import camada as passa_camada  # noqa: E402

HITS = pathlib.Path(os.environ.get("SIENA_HITS", RAIZ / "local" / "vendor" / "hits"))
REDE = REDES / "tile_cnn"
PROC = "tile_cnn_online"
NI = 7                          # amostras por janela
MASCARA = 2340 / 3564           # cruzamentos cheios na máscara do HITS (bunch_train_mask.mif)
RELOGIO_MHZ = 40.0
RESULTADOS = AQUI / "results"
SAIDA_MD = RESULTADOS / "hits_online.md"
SAIDA_JSON = RESULTADOS / "hits_online.json"
MODULOS_SAPHO = ["win_select.v", "win_fifo.v", "win_link.v"]     # de rtl/, os que este conjunto usa

# o pulso de cada forma do HITS: o define que a escolhe (rtl/hits.v)
FORMAS = {"fenics": "", "csa": "USE_SHAPER_CSA_CR4RC", "crrc": "USE_SHAPER_CRRC", "lar": "USE_SHAPER_LAR"}
MIF = {  # parâmetro do hits: arquivo, relativo a hits/rtl/components/
    "BUNCH_MEM": "hit_generation/bunch_train_mask.mif",
    "MEM_ENG0": "energy/energy_icdf_paper_0.mif",
    "MEM_ENG1": "energy/energy_icdf_paper_1.mif",
    "MEM_ENG2": "energy/energy_icdf_paper_2.mif",
    "MEM_SEG": "energy/energy_seg_default.mif",
    "MEM_GAUSS": "noise/noise_gauss_s4.mif",
    "MEM_GAUSS_PHASE": "noise/noise_gauss_s4.mif",
    "MEM_PH_FENICS": "shaper/shaper_fenics_phase.mif",
    "MEM_PH_CSA": "shaper/shaper_csa_cr4rc_phase.mif",
    "MEM_NOISE0": "noise/noise_s4_icdf0.mif",
    "MEM_NOISE1": "noise/noise_s4_icdf1.mif",
    "MEM_NOISE2": "noise/noise_s4_icdf2.mif",
}


# ---------------------------------------------------------------- geração

def programa(nb):
    return "\n".join([
        "// Escrito por experiments/hits_online/hits_online.py: não editar.",
        "// A janela de %d amostras chega pelo link 1 (win_link, a fila do gatilho)," % NI,
        "// vai para a NPU da tile_cnn no link 0 (link_sapho) e a amplitude sai na porta 0.",
        "#NUBITS %d" % nb, "#NUIOIN 1", "#NUIOOU 1", "",
        "void main()", "{", "    int j;", "    while (1)", "    {",
        "        for (j = 0; j < %d; j++) toma_sync(0, cade_sync(1));" % NI,
        "        out(0, cade_sync(0));", "    }", "}", ""])


def topo(nome, a, npu, nb, sb, fa):
    xb, nm = npu["XB"], npu["NM"]
    mif = ",\n".join("        .%s(\"hits/rtl/components/%s\")" % kv for kv in MIF.items())
    return "\n".join([
        "`timescale 1ns / 1ps",
        "// " + "=" * 72 + " //",
        "// Module Name: %s" % nome,
        "// Description: Written by experiments/hits_online/hits_online.py: do not",
        "//              edit. Online reconstruction on one clock, one bunch",
        "//              crossing per cycle: HITS makes the ADC samples of one",
        "//              channel, win_select picks the windows with a pulse,",
        "//              win_fifo queues them, and the SAPHO processor %s" % PROC,
        "//              takes each window on link 1 (win_link) and hands it to",
        "//              the NPU of tile_cnn (%d MAC%s) on link 0 (link_sapho);" % (nm, "" if nm == 1 else "s"),
        "//              the amplitude comes out on its port 0 (y, y_en). The",
        "//              other outputs are there to be watched.",
        "// " + "=" * 72 + " //",
        "module %s (" % nome,
        "    input                    clk,",
        "    input                    rst,",
        "    output signed %-10s y," % ("[%d:0]" % (nb - 1)),
        "    output                   y_en,",
        "    output                   hit,",
        "    output        [12:0]     energy,",
        "    output signed [29:0]     pulse,",
        "    output        %-10s sample," % ("[%d:0]" % (sb - 1)),
        "    output                   win_trig,",
        "    output                   win_accept,",
        "    output                   win_drop,",
        "    output        %-10s window" % ("[%d:0]" % (NI * xb - 1)),
        ");", "",
        "// Auxiliar Wires",
        "    wire                    full;",
        "    wire                    empty;",
        "    wire                    pop;",
        "    wire [%d:0] head;" % (NI * xb - 1),
        "    wire                    w_cade;",
        "    wire                    w_taqui;",
        "    wire [%d:0] w_dado;" % (nb - 1),
        "    wire                    toma;",
        "    wire                    valeu;",
        "    wire                    cade;",
        "    wire                    taqui;",
        "    wire [%d:0] toma_dado;" % (nb - 1),
        "    wire [%d:0] cade_dado;" % (nb - 1),
        "    wire                    x_valid;",
        "    wire                    x_ready;",
        "    wire [%d:0] x_data;" % (xb - 1),
        "    wire                    y_valid;",
        "    wire [%d:0] y_data;" % (nm * xb - 1),
        "    wire                    done;",
        "    wire [0:0]              out_en;", "",
        "    assign y_en = out_en[0];", "",
        "// Instances",
        "    hits #(",
        "        .OCCUPANCY_INIT(16'd%d)," % a.ocupacao,
        "        .PEDESTAL_INIT(13'd%d)," % a.pedestal,
        "        .LAR_DIR(\"hits/rtl/components/shaper/lar/\"),",
        mif,
        "    ) u_hits (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .addr(4'd0),",
        "        .wdata(16'd0),",
        "        .wr(1'b0),",
        "        .rd(1'b0),",
        "        .rdata(),",
        "        .hits_out(hit),",
        "        .bt_mask_out(),",
        "        .energy_out(),",
        "        .event_bt(energy),",
        "        .event_all(),",
        "        .shaper_out(pulse),",
        "        .shaper_corrupted(),",
        "        .shaper_clip(sample),",
        "        .noise_out()",
        "    );", "",
        "    win_select #(",
        "        .SB(%d)," % sb,
        "        .XB(%d)," % xb,
        "        .FA(%d)," % fa,
        "        .NI(%d)," % NI,
        "        .PEDESTAL(%d)," % a.pedestal,
        "        .THRESH(%d)" % a.limiar,
        "    ) u_select (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .sample(sample),",
        "        .trig(win_trig),",
        "        .window(window)",
        "    );", "",
        "    win_fifo #(",
        "        .WIDTH(%d)," % (NI * xb),
        "        .DEPTH(%d)" % a.fila,
        "    ) u_fifo (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .push(win_trig),",
        "        .din(window),",
        "        .pop(pop),",
        "        .head(head),",
        "        .empty(empty),",
        "        .full(full),",
        "        .accept(win_accept),",
        "        .drop(win_drop)",
        "    );", "",
        "    win_link #(",
        "        .NB(%d)," % nb,
        "        .XB(%d)," % xb,
        "        .NI(%d)" % NI,
        "    ) u_win_link (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .cade(w_cade),",
        "        .empty(empty),",
        "        .head(head),",
        "        .taqui(w_taqui),",
        "        .cade_dado(w_dado),",
        "        .pop(pop)",
        "    );", "",
        "    %s u_sapho (" % PROC,
        "        .clk(clk),",
        "        .rst(rst),",
        "        .out(y),",
        "        .out_en(out_en),",
        "        .toma_0(toma),",
        "        .valeu_0(valeu),",
        "        .cade_0(cade),",
        "        .taqui_0(taqui),",
        "        .cade_dado_0(cade_dado),",
        "        .cade_1(w_cade),",
        "        .taqui_1(w_taqui),",
        "        .cade_dado_1(w_dado),",
        "        .toma_dado(toma_dado)",
        "    );", "",
        "    link_sapho #(",
        "        .NB(%d)," % nb,
        "        .XB(%d)," % xb,
        "        .NM(%d)," % nm,
        "        .NO(1)",
        "    ) u_link (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .toma(toma),",
        "        .valeu(valeu),",
        "        .toma_dado(toma_dado),",
        "        .cade(cade),",
        "        .taqui(taqui),",
        "        .cade_dado(cade_dado),",
        "        .x_valid(x_valid),",
        "        .x_data(x_data),",
        "        .x_ready(x_ready),",
        "        .y_valid(y_valid),",
        "        .y_data(y_data)",
        "    );", "",
        "    net_tile_cnn u_net (",
        "        .clk(clk),",
        "        .rst(rst),",
        "        .x_valid(x_valid),",
        "        .x_data(x_data),",
        "        .x_ready(x_ready),",
        "        .y_valid(y_valid),",
        "        .y_data(y_data),",
        "        .done(done)",
        "    );", "", "endmodule", ""])


def testbench(nome, ncruz, npu, nb, sb):
    xb = npu["XB"]
    pals = ", ".join("$signed(window[%d:%d])" % (k * xb + xb - 1, k * xb) for k in range(NI))
    return "\n".join([
        "`timescale 1ns / 1ps",
        "// " + "=" * 72 + " //",
        "// Module Name: hits_online_tb",
        "// Description: Written by experiments/hits_online/hits_online.py: do not",
        "//              edit. Runs %s for %d bunch crossings at 40 MHz" % (nome, ncruz),
        "//              and writes what the analysis needs:",
        "//                bc.txt       per crossing: hit, true energy, noiseless",
        "//                             pulse (2^10 per ADC count), ADC sample",
        "//                janelas.txt  per window the trigger offered: crossing,",
        "//                             1 queued or 0 lost, the 7 words",
        "//                saidas.txt   per processor output: crossing, value",
        "//              The check is done by the script, not here.",
        "// " + "=" * 72 + " //",
        "module hits_online_tb;", "",
        "    localparam NBC = %d;" % ncruz, "",
        "    reg                     clk = 0;",
        "    reg                     rst = 1;",
        "    wire signed [%d:0] y;" % (nb - 1),
        "    wire                    y_en;",
        "    wire                    hit;",
        "    wire        [12:0]      energy;",
        "    wire signed [29:0]      pulse;",
        "    wire        [%d:0]      sample;" % (sb - 1),
        "    wire                    trig;",
        "    wire                    accept;",
        "    wire                    drop;",
        "    wire        [%d:0]     window;" % (NI * xb - 1), "",
        "    %s dut (" % nome,
        "        .clk(clk),",
        "        .rst(rst),",
        "        .y(y),",
        "        .y_en(y_en),",
        "        .hit(hit),",
        "        .energy(energy),",
        "        .pulse(pulse),",
        "        .sample(sample),",
        "        .win_trig(trig),",
        "        .win_accept(accept),",
        "        .win_drop(drop),",
        "        .window(window)",
        "    );", "",
        "    always #12.5 clk = ~clk;            // 40 MHz: one bunch crossing per cycle", "",
        "    integer f_bc, f_win, f_y;",
        "    integer bc = 0, n_trig = 0, n_acc = 0, n_drop = 0, n_y = 0;", "",
        "    initial begin",
        "        f_bc  = $fopen(\"bc.txt\", \"w\");",
        "        f_win = $fopen(\"janelas.txt\", \"w\");",
        "        f_y   = $fopen(\"saidas.txt\", \"w\");",
        "        repeat (4) @(negedge clk);",
        "        rst = 0;",
        "    end", "",
        "    always @(posedge clk) begin",
        "        if (!rst) begin",
        "            $fwrite(f_bc, \"%0d %0d %0d %0d\\n\", hit, energy, pulse, sample);",
        "            if (trig) begin",
        "                n_trig = n_trig + 1;",
        "                if (accept) n_acc = n_acc + 1;",
        "                if (drop) n_drop = n_drop + 1;",
        "                $fwrite(f_win, \"%%0d %%0d%s\\n\", bc, accept, %s);" % (" %0d" * NI, pals),
        "            end",
        "            if (y_en) begin",
        "                n_y = n_y + 1;",
        "                $fwrite(f_y, \"%0d %0d\\n\", bc, y);",
        "            end",
        "            bc = bc + 1;",
        "            if (bc == NBC) begin",
        "                $display(\"hits_online_tb: done, %0d crossings, %0d windows offered, %0d queued, %0d lost, %0d outputs\",",
        "                         bc, n_trig, n_acc, n_drop, n_y);",
        "                $fclose(f_bc);",
        "                $fclose(f_win);",
        "                $fclose(f_y);",
        "                $finish;",
        "            end",
        "        end",
        "    end", "", "endmodule", ""])


def copia_hits(destino, forma):
    """os fontes e os .mif do HITS em DESTINO/hits/, e antes deles o define do pulso; devolve os fontes"""
    (destino / "hits").mkdir()
    opcoes = destino / "hits" / "hits_options.v"
    opcoes.write_text("// Written by experiments/hits_online: the pulse of HITS (rtl/hits.v)\n"
                      + ("`define %s\n" % FORMAS[forma] if FORMAS[forma] else "// FENICS, the default\n"),
                      encoding="utf-8")
    fontes = ["hits/hits_options.v"]
    for f in sorted((HITS / "rtl").rglob("*")):
        if f.suffix in (".v", ".mif"):
            alvo = destino / "hits" / f.relative_to(HITS)
            alvo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, alvo)
            if f.suffix == ".v":
                fontes.append(alvo.relative_to(destino).as_posix())
    return fontes


def copia_modulos(destino, nomes):
    """os módulos de experiments/hits_online/rtl/ em DESTINO/win/; devolve os fontes"""
    (destino / "win").mkdir()
    for n in nomes:
        shutil.copyfile(AQUI / "rtl" / n, destino / "win" / n)
    return ["win/" + n for n in nomes]


def commit_hits():
    try:
        return subprocess.run(["git", "-C", str(HITS), "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        return ""


def gera(a):
    if not (HITS / "rtl" / "hits.v").exists():
        raise SystemExit("HITS não encontrado em %s: clone github.com/nipscernlab/hits ali ou defina SIENA_HITS" % HITS)
    rede = json.load(open(REDE / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    nm = npu_compiler.macs_uteis(camadas, a.macs)
    nome = "hits_online_m%d" % nm
    destino = pathlib.Path(a.saida).resolve() if a.saida else GERADO / nome
    clear_output(destino)
    destino = pasta_saida(destino, destino.name)
    _, npu, previsto = npu_fixed.gera_serie(REDE, nm, None, dentro=destino / "net")
    fa = rede["fracao_ativacoes"]
    sb = camadas[0]["bits_entrada"] - fa
    nb = npu["XB"]
    assert npu["XB"] == camadas[0]["bits_entrada"], "a janela entra na NPU com os bits da primeira camada"

    fontes = copia_hits(destino, a.forma) + copia_modulos(destino, MODULOS_SAPHO)

    registra_processador(destino, PROC)
    (destino / PROC / (PROC + ".cmm")).write_text(programa(nb), encoding="utf-8")
    (destino / (nome + ".v")).write_text(topo(nome, a, npu, nb, sb, fa), encoding="utf-8")
    ncruz = a.orbitas * 3564
    (destino / "hits_online_tb.v").write_text(testbench(nome, ncruz, npu, nb, sb), encoding="utf-8")
    fecha_projeto(destino, fontes + ["net/npu.v", "net/net.v", nome + ".v"], nome, "hits_online_tb.v")
    commit = commit_hits()
    marca = le_marca(destino)
    marca["generated"] = {"by": "experiments/hits_online/hits_online.py", "macs": nm, "hits_commit": commit,
                          "occupancy": a.ocupacao, "pedestal": a.pedestal, "threshold": a.limiar,
                          "queue": a.fila, "crossings": ncruz, "shaper": a.forma,
                          "predicted_npu_latency": previsto, "top": nome, "testbench": "hits_online_tb.v"}
    grava_marca(destino, marca)
    return destino, rede, npu, previsto, commit


# ---------------------------------------------------------------- análise

def le_bc(pasta):
    hit, eng, pul, amo = [], [], [], []
    with open(pasta / "bc.txt") as f:
        for linha in f:
            h, e, p, s = linha.split()
            hit.append(int(h)); eng.append(int(e)); pul.append(int(p)); amo.append(int(s))
    return hit, eng, pul, amo


def le_janelas(pasta):
    j = []
    with open(pasta / "janelas.txt") as f:
        for linha in f:
            v = [int(x) for x in linha.split()]
            j.append((v[0], v[1], v[2:]))
    return j


def le_saidas(pasta):
    with open(pasta / "saidas.txt") as f:
        return [tuple(int(x) for x in linha.split()) for linha in f]


def resposta(hit, eng, serie, escala, isola=12, alcance=16):
    """a resposta média da série a um acerto isolado, por unidade de energia, de 0 a alcance-1 cruzamentos depois"""
    n = len(hit)
    acertos = [i for i in range(n) if hit[i] and eng[i] > 0]
    soma, cont = [0.0] * alcance, 0
    for k, i in enumerate(acertos):
        if i + alcance >= n or i < isola:
            continue
        if (k > 0 and i - acertos[k - 1] < isola) or (k + 1 < len(acertos) and acertos[k + 1] - i < isola):
            continue
        if eng[i] < 20:
            continue
        for d in range(alcance):
            soma[d] += serie[i + d] / escala / eng[i]
        cont += 1
    return [s / cont for s in soma] if cont else None, cont


def ajuste(janela, forma):
    """a amplitude por mínimos quadrados: a janela contra a forma do pulso"""
    return sum(x * h for x, h in zip(janela, forma)) / sum(h * h for h in forma)


def estatistica(erros):
    n = len(erros)
    if not n:
        return {"n": 0}
    media = sum(erros) / n
    rms = math.sqrt(sum(e * e for e in erros) / n)
    dp = math.sqrt(sum((e - media) ** 2 for e in erros) / n)
    return {"n": n, "media": media, "dp": dp, "rms": rms}


def analisa(destino, rede, npu, a):
    hit, eng, pul, amo = le_bc(destino)
    janelas = le_janelas(destino)
    saidas = le_saidas(destino)
    camadas = rede["camadas"]
    fa = rede["fracao_ativacoes"]
    xb, ab = npu["XB"], npu["AB"]
    r = {}

    # o atraso da janela: a palavra mais nova é a amostra de L cruzamentos antes
    escala = 1 << fa
    atraso = None
    for L in range(0, 4):
        if all(all(w[k] == ((amo[c - L - (NI - 1 - k)] - a.pedestal) * escala)
                   for k in range(NI)) for c, _, w in janelas[:50] if c - L - NI >= 0):
            atraso = L
            break
    r["atraso_janela"] = atraso

    # a forma do pulso do HITS, em amostras do ADC e no pulso sem ruído
    h_adc, n_iso = resposta(hit, eng, [s - a.pedestal for s in amo], 1.0)
    h_pul, _ = resposta(hit, eng, pul, 1024.0)
    pico = max(range(len(h_adc)), key=lambda d: h_adc[d]) if h_adc else None
    r["acertos_isolados"] = n_iso
    r["pico_cruzamentos"] = pico                   # do acerto à amostra do pico, no ADC
    if h_adc:
        forma = [h_adc[pico + d] if 0 <= pico + d < len(h_adc) else 0.0 for d in range(-3, 4)]
        r["altura_pico"] = forma[3]                # amostra do pico por unidade de energia
        r["forma_hits"] = [round(v / forma[3], 4) for v in forma]
        r["forma_pulso_sem_ruido_max"] = round(max(h_pul), 4)
    else:
        forma = None

    # 1. bit a bit: as saídas contra o modelo de referência nas janelas que entraram na fila
    aceitas = [(c, w) for c, ok, w in janelas if ok]
    erros, refs = 0, []
    for (c, w), (cy, y) in zip(aceitas, saidas):
        v = w
        for cam in camadas:
            v = passa_camada(v, cam, ab, xb)
        refs.append(v[0])
        if v[0] != y:
            erros += 1
    r["saidas"] = len(saidas)
    r["erros_bit_a_bit"] = erros

    # 2. ciclos por janela: entre saídas seguidas com a fila ocupada no meio
    tempos = [saidas[i][0] - saidas[i - 1][0] for i in range(1, len(saidas))]
    r["ciclos_por_janela_min"] = min(tempos) if tempos else None

    # 3. a amplitude contra a verdade
    ncruz = len(amo)
    r["cruzamentos"] = ncruz
    r["acertos"] = sum(hit)
    r["acertos_com_energia"] = sum(1 for e in eng if e > 0)
    r["janelas_oferecidas"] = len(janelas)
    r["janelas_aceitas"] = len(aceitas)
    r["janelas_perdidas"] = len(janelas) - len(aceitas)

    def verdade(c):
        """a energia do acerto cujo pico é o centro da janela oferecida no cruzamento c"""
        centro = c - atraso - (NI // 2)
        i = centro - pico
        return eng[i] if 0 <= i < ncruz else 0

    def compara(lista):
        cnn, cen, aju, falsas = [], [], [], 0
        for c, w, y in lista:
            e = verdade(c)
            if e == 0:
                falsas += 1
                continue
            x = [v / escala for v in w]
            cnn.append(y / escala - e)
            cen.append(x[NI // 2] / r["altura_pico"] - e)
            aju.append(ajuste(x, forma) - e)
        return {"janelas": len(lista), "sem_acerto_no_centro": falsas,
                "cnn": estatistica(cnn), "amostra_central": estatistica(cen), "ajuste_forma_hits": estatistica(aju)}

    r["processadas"] = compara([(c, w, y) for (c, w), (_, y) in zip(aceitas, saidas)])
    # as mesmas contas em todas as janelas oferecidas, com o modelo de referência no lugar do hardware
    todas = []
    for c, ok, w in janelas:
        v = w
        for cam in camadas:
            v = passa_camada(v, cam, ab, xb)
        todas.append((c, w, v[0]))
    r["todas_oferecidas"] = compara(todas)

    # eficiência do gatilho: acertos com pico encontrado entre as janelas oferecidas
    centros = {c - atraso - (NI // 2) for c, _, _ in janelas}
    achados = sum(1 for i in range(ncruz) if eng[i] > 0 and i + pico in centros)
    acima = sum(1 for i in range(ncruz) if eng[i] * r["altura_pico"] >= a.limiar)
    r["acertos_achados_pelo_gatilho"] = achados
    r["acertos_acima_do_limiar"] = acima
    return r


# ---------------------------------------------------------------- relatório

def capacidade(camadas, nm, extra):
    """ciclos por janela previstos e janelas por segundo a 40 MHz"""
    ciclos = npu_fixed.latencia_serie(camadas, nm) + extra
    return ciclos, RELOGIO_MHZ * 1e6 / ciclos


def grava(nome, a, r, previsto, commit, rede):
    dados = json.loads(SAIDA_JSON.read_text(encoding="utf-8")) if SAIDA_JSON.exists() else {}
    dados[nome] = {"parametros": vars(a), "hits_commit": commit, "npu_prevista": previsto, "resultado": r}
    RESULTADOS.mkdir(exist_ok=True)
    SAIDA_JSON.write_text(json.dumps(dados, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tabela(dados, rede)


def tabela(dados, rede):
    """results/hits_online.md desta pasta, de todas as rodadas de results/hits_online.json"""
    camadas = rede["camadas"]
    linhas = ["# O HITS alimentando o SAPHO com a NPU da tile_cnn", "",
              "Escrito por experiments/hits_online/hits_online.py. Um circuito só, num relógio só (um ciclo por",
              "cruzamento, 40 MHz): o HITS gera as amostras de um canal, o gatilho (máximo local acima do limiar)",
              "põe a janela de 7 amostras numa fila, o SAPHO a tira pelo link 1 e entrega à NPU no link 0, e a",
              "amplitude sai na porta 0. Tudo em simulação; a área e a frequência deste circuito no Quartus estão",
              "em hits_quartus.md.", "",
              "Ocupação em 1/65536 dos cruzamentos cheios (a máscara tem 2340 de 3564). Erro da amplitude em",
              "contagens do ADC, contra a energia do acerto do HITS, só nas janelas com acerto no centro.", "",
              "| rodada | pulso | MACs | ocupação | órbitas | acertos | janelas oferecidas | aceitas | perdidas "
              "| saídas | erros bit a bit | ciclos por janela | CNN: média / desvio | amostra central: média / desvio "
              "| ajuste à forma: média / desvio |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, d in dados.items():
        p, x = d["parametros"], d["resultado"]
        t = x["todas_oferecidas"]

        def md(s):
            return "%.1f / %.1f" % (s["media"], s["dp"]) if s.get("n") else "-"
        linhas.append("| %s | %s | %d | %d | %d | %d | %d | %d | %d | %d | %d | %s | %s | %s | %s |" % (
            n, p["forma"], p["macs"], p["ocupacao"], p["orbitas"], x["acertos"], x["janelas_oferecidas"],
            x["janelas_aceitas"], x["janelas_perdidas"], x["saidas"], x["erros_bit_a_bit"],
            x["ciclos_por_janela_min"], md(t["cnn"]), md(t["amostra_central"]), md(t["ajuste_forma_hits"])))
    linhas += ["", "As três colunas de erro são sobre todas as janelas oferecidas, aceitas ou não: nas perdidas a",
               "CNN foi calculada pelo modelo de referência, que nas processadas deu os mesmos bits do hardware.",
               "", "## Quantas janelas por segundo cabem", "",
               "Ciclos por janela previstos pela latência da série (siena/npu_fixed.py) mais os ciclos do link",
               "medidos na simulação de 16 MACs. Na forma em série a tile_cnn aceita no máximo 16 MACs: o número",
               "tem que dividir os 16 filtros da segunda conv1D.", "",
               "A última coluna é a ocupação em que a taxa média de acertos iguala a capacidade. Os acertos",
               "chegam ao acaso e a fila é finita, então a perda começa antes dela; e só os acertos acima do",
               "limiar disparam o gatilho.", "",
               "| MACs | ciclos por janela | janelas por segundo a 40 MHz | fração dos cruzamentos | ocupação de saturação |",
               "|---|---|---|---|---|"]
    extra = None
    for n, d in dados.items():
        if d["parametros"]["macs"] == 16 and d["resultado"].get("ciclos_por_janela_min"):
            extra = d["resultado"]["ciclos_por_janela_min"] - npu_fixed.latencia_serie(camadas, 16)
    extra = extra if extra is not None else 53
    for nm in (1, 2, 4, 8, 16):
        ciclos, taxa = capacidade(camadas, nm, extra)
        frac = 1.0 / ciclos
        occ = frac / MASCARA * 65536
        linhas.append("| %d | %d | %.0f | 1 em %d | %.0f / 65536 (%.3f%%) |" % (nm, ciclos, taxa, ciclos, occ,
                                                                                100 * frac / MASCARA))
    SAIDA_MD.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--macs", type=int, default=16, help="MACs da NPU (potência de 2, até 16 na tile_cnn)")
    p.add_argument("--ocupacao", type=int, default=33, help="ocupação do HITS, em 1/65536 dos cruzamentos cheios")
    p.add_argument("--orbitas", type=int, default=100, help="órbitas simuladas (3564 cruzamentos cada)")
    p.add_argument("--pedestal", type=int, default=30, help="pedestal do HITS, em contagens do ADC")
    p.add_argument("--limiar", type=int, default=20, help="limiar do gatilho, em contagens acima do pedestal")
    p.add_argument("--fila", type=int, default=8, help="janelas na fila (potência de 2)")
    p.add_argument("--forma", choices=sorted(FORMAS), default="fenics", help="o pulso do HITS")
    p.add_argument("--nome", default=None, help="nome da rodada na tabela (padrão: o da pasta)")
    p.add_argument("--saida", default=None, help="pasta gerada (padrão: build/hits_online_mM)")
    p.add_argument("--icarus", action="store_true", help="simular com o Icarus mesmo com o Verilator instalado")
    a = p.parse_args()

    destino, rede, npu, previsto, commit = gera(a)
    print("gerado     %s (HITS %s, NPU de %d MACs, %d ciclos previstos por inferência)"
          % (mostra(destino), commit or "?", npu["NM"], previsto))
    if a.icarus:
        simulate.engine_for = lambda folder, wave=False: "icarus"
    motor, texto = simulate.simulate(destino)
    m = re.search(r"hits_online_tb: done[^\n]*", texto)
    if not m:
        print(texto[-3000:])
        raise SystemExit("a simulação não terminou")
    print("simulado   %s (%s)" % (m.group(0), motor))
    r = analisa(destino, rede, npu, a)
    nome = a.nome or destino.name
    grava(nome, a, r, previsto, commit, rede)
    print(json.dumps(r, indent=1, ensure_ascii=False))
    print("tabela     %s" % mostra(SAIDA_MD))


if __name__ == "__main__":
    main()
