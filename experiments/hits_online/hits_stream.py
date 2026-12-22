"""O HITS ligado direto ao circuito de fluxo de uma rede, sem o SAPHO: uma amplitude por cruzamento.

Uso, da raiz do projeto:

    python3 experiments/hits_online/hits_stream.py [--rede PASTA] [--ocupacao N] [--orbitas N]
        [--relogio MHZ] ...

Dois relógios, que na placa sairiam do mesmo PLL:

  40 MHz, um ciclo por cruzamento
      hits          o simulador do grupo, com o barramento de configuração
                    parado (a mesma cópia de hits_online.py)
      sample_scale  a amostra do ADC sem o pedestal, na escala de entrada da
                    rede (vezes 2^6, 18 bits)
  K x 40 MHz (--relogio; o padrão, 200 MHz, dá K = 5)
      cross_sample  traz cada amostra para o relógio rápido e marca in_valid,
                    exatamente a cada K ciclos
      net_REDE      o circuito do modo stream do siena (siena/dataflow_stream.py)
                    da rede de --rede (padrão: networks/tile_cnn): guarda as
                    W últimas amostras (7 na tile_cnn) e dá uma amplitude por
                    amostra, com latência fixa. A primeira camada tem de ser
                    uma conv1D de um canal: uma amostra por cruzamento

Sem gatilho e sem fila: toda amostra entra e toda janela sai, nada se perde.
O processador não está no caminho dos dados.

O testbench gera o relógio rápido e tira dele o de 40 MHz, contando K ciclos,
para a razão ser exata. Grava bc.txt (por cruzamento: acerto, energia
verdadeira, pulso sem ruído, amostra do ADC), entradas.txt (cada in_valid da
rede: ciclo rápido e palavra) e saidas.txt (cada out_valid: ciclo rápido e
amplitude). Depois, este script confere:

  1. o ritmo: in_valid e out_valid exatamente a cada K ciclos, e a latência
     medida contra a prevista por siena/dataflow_stream.py;
  2. que cada palavra de entrada é a amostra do HITS do cruzamento certo;
  3. cada saída, bit a bit, contra o modelo de referência (siena/reference.py,
     com as larguras de cada camada, a conta do modo stream) na janela das W
     últimas entradas, por uma cópia em numpy do modelo, conferida antes
     contra ele;
  4. a amplitude contra a energia verdadeira, nos cruzamentos com acerto e em
     todos (verdade zero onde não houve acerto), ao lado da amostra central e
     do ajuste à forma do pulso do HITS.

Numa rede de pesos aleatórios (as de experiments/redes_pequenas), os itens 1
a 3 valem e o 4 não mede nada: a saída dela não é uma energia.

Grava experiments/hits_online/results/hits_stream.md e .json, uma linha por
rodada (a rodada de mesmo nome é substituída). A pasta gerada (padrão
build/hits_stream_kK para a tile_cnn, build/hits_stream_REDE_kK para outra)
simula sozinha, como as do siena.
"""
import argparse
import json
import pathlib
import re
import sys

import numpy as np

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent.parent))      # the siena package
sys.path.insert(0, str(AQUI))
import hits_online as base  # noqa: E402
from siena import simulate, dataflow_stream as stream  # noqa: E402
from siena.flow import clear_output  # noqa: E402
from siena.paths import GERADO, fecha_projeto, grava_marca, le_marca, mostra, pasta_saida  # noqa: E402
from siena.reference import ativacoes_lidas, camada as passa_camada  # noqa: E402

TAXA_MHZ = 40
SAIDA_MD = base.RESULTADOS / "hits_stream.md"
SAIDA_JSON = base.RESULTADOS / "hits_stream.json"
MODULOS = ["sample_scale.v", "cross_sample.v"]


# ---------------------------------------------------------------- geração

def topo(nome, rede, a, k, xb, yb, sb, fa, mult, plano):
    mif = ",\n".join("        .%s(\"hits/rtl/components/%s\")" % kv for kv in base.MIF.items())
    return "\n".join([
        "`timescale 1ns / 1ps",
        "// " + "=" * 72 + " //",
        "// Module Name: %s" % nome,
        "// Description: Written by experiments/hits_online/hits_stream.py: do not",
        "//              edit. Online reconstruction with no processor: HITS",
        "//              makes the ADC samples of one channel on clk40, one per",
        "//              bunch crossing; sample_scale puts each in the input",
        "//              scale of the network; cross_sample carries it to clk_f,",
        "//              %d times faster; and the stream circuit of %s" % (k, rede),
        "//              (siena/dataflow_stream.py, %d multipliers, %s) gives one" % (mult, plano),
        "//              amplitude per sample, every %d cycles of clk_f. The two" % k,
        "//              clocks must come from one PLL (see cross_sample).",
        "// " + "=" * 72 + " //",
        "module %s (" % nome,
        "    input                    clk40,",
        "    input                    rst40,",
        "    input                    clk_f,",
        "    input                    rst_f,",
        "    output                   hit,",
        "    output        [12:0]     energy,",
        "    output signed [29:0]     pulse,",
        "    output        %-10s sample," % ("[%d:0]" % (sb - 1)),
        "    output        %-10s x," % ("[%d:0]" % (xb - 1)),
        "    output                   x_valid,",
        "    output        %-10s y," % ("[%d:0]" % (yb - 1)),
        "    output                   y_valid",
        ");", "",
        "// Auxiliar Wires",
        "    wire [%d:0] x40;" % (xb - 1), "",
        "// Instances",
        "    hits #(",
        "        .OCCUPANCY_INIT(16'd%d)," % a.ocupacao,
        "        .PEDESTAL_INIT(13'd%d)," % a.pedestal,
        "        .LAR_DIR(\"hits/rtl/components/shaper/lar/\"),",
        mif,
        "    ) u_hits (",
        "        .clk(clk40),",
        "        .rst(rst40),",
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
        "    sample_scale #(",
        "        .SB(%d)," % sb,
        "        .XB(%d)," % xb,
        "        .FA(%d)," % fa,
        "        .PEDESTAL(%d)" % a.pedestal,
        "    ) u_scale (",
        "        .sample(sample),",
        "        .x(x40)",
        "    );", "",
        "    cross_sample #(",
        "        .XB(%d)" % xb,
        "    ) u_cross (",
        "        .clk_src(clk40),",
        "        .rst_src(rst40),",
        "        .x_src(x40),",
        "        .clk_dst(clk_f),",
        "        .rst_dst(rst_f),",
        "        .x_dst(x),",
        "        .valid_dst(x_valid)",
        "    );", "",
        "    net_%s u_net (" % rede,
        "        .clk(clk_f),",
        "        .rst(rst_f),",
        "        .x(x),",
        "        .in_valid(x_valid),",
        "        .y(y),",
        "        .out_valid(y_valid)",
        "    );", "", "endmodule", ""])


def testbench(nome, ncruz, k, xb, yb, sb):
    return "\n".join([
        "`timescale 1ns / 1ps",
        "// " + "=" * 72 + " //",
        "// Module Name: hits_stream_tb",
        "// Description: Written by experiments/hits_online/hits_stream.py: do not",
        "//              edit. Runs %s for %d bunch crossings. clk_f is free;" % (nome, ncruz),
        "//              clk40 is made from it, one rising edge every K = %d" % k,
        "//              cycles, so the ratio is exact. Writes what the analysis",
        "//              needs:",
        "//                bc.txt        per crossing: hit, true energy, noiseless",
        "//                              pulse (2^10 per ADC count), ADC sample",
        "//                entradas.txt  per x_valid: clk_f cycle, x",
        "//                saidas.txt    per y_valid: clk_f cycle, y",
        "//              The check is done by the script, not here.",
        "// " + "=" * 72 + " //",
        "module hits_stream_tb;", "",
        "    localparam NBC = %d, K = %d;" % (ncruz, k),
        "    localparam real HALF = 12.5 / K;    // half a period of clk_f, in ns", "",
        "    reg                     clk_f = 0;",
        "    reg                     clk40 = 0;",
        "    reg                     rst_f = 1;",
        "    reg                     rst40 = 1;",
        "    wire                    hit;",
        "    wire        [12:0]      energy;",
        "    wire signed [29:0]      pulse;",
        "    wire        [%d:0]      sample;" % (sb - 1),
        "    wire signed [%d:0]      x;" % (xb - 1),
        "    wire                    x_valid;",
        "    wire signed [%d:0]      y;" % (yb - 1),
        "    wire                    y_valid;", "",
        "    %s dut (" % nome,
        "        .clk40(clk40),",
        "        .rst40(rst40),",
        "        .clk_f(clk_f),",
        "        .rst_f(rst_f),",
        "        .hit(hit),",
        "        .energy(energy),",
        "        .pulse(pulse),",
        "        .sample(sample),",
        "        .x(x),",
        "        .x_valid(x_valid),",
        "        .y(y),",
        "        .y_valid(y_valid)",
        "    );", "",
        "    always #(HALF) clk_f = ~clk_f;", "",
        "    // clk40: high in the first K / 2 cycles of clk_f out of every K",
        "    integer phase = 0;",
        "    always @(posedge clk_f) begin",
        "        phase <= (phase == K - 1) ? 0 : phase + 1;",
        "        clk40 <= (phase == K - 1) || (phase < K / 2 - 1);",
        "    end", "",
        "    integer f_bc, f_x, f_y;",
        "    integer bc = 0, cycle = 0, n_x = 0, n_y = 0;", "",
        "    initial begin",
        "        f_bc = $fopen(\"bc.txt\", \"w\");",
        "        f_x  = $fopen(\"entradas.txt\", \"w\");",
        "        f_y  = $fopen(\"saidas.txt\", \"w\");",
        "        repeat (4) @(posedge clk40);",
        "        @(negedge clk_f);",
        "        rst40 = 0;",
        "        rst_f = 0;",
        "    end", "",
        "    always @(posedge clk_f) begin",
        "        if (!rst_f) begin",
        "            cycle = cycle + 1;",
        "            if (x_valid) begin",
        "                n_x = n_x + 1;",
        "                $fwrite(f_x, \"%0d %0d\\n\", cycle, x);",
        "            end",
        "            if (y_valid) begin",
        "                n_y = n_y + 1;",
        "                $fwrite(f_y, \"%0d %0d\\n\", cycle, y);",
        "            end",
        "        end",
        "    end", "",
        "    always @(posedge clk40) begin",
        "        if (!rst40) begin",
        "            $fwrite(f_bc, \"%0d %0d %0d %0d\\n\", hit, energy, pulse, sample);",
        "            bc = bc + 1;",
        "            if (bc == NBC) begin",
        "                $display(\"hits_stream_tb: done, %0d crossings, %0d inputs, %0d outputs, %0d fast cycles\",",
        "                         bc, n_x, n_y, cycle);",
        "                $fclose(f_bc);",
        "                $fclose(f_x);",
        "                $fclose(f_y);",
        "                $finish;",
        "            end",
        "        end",
        "    end", "", "endmodule", ""])


def gera(a):
    if not (base.HITS / "rtl" / "hits.v").exists():
        raise SystemExit("HITS não encontrado em %s: clone github.com/nipscernlab/hits ali ou defina SIENA_HITS"
                         % base.HITS)
    if a.relogio % TAXA_MHZ:
        raise SystemExit("--relogio %d não é múltiplo de %d MHz" % (a.relogio, TAXA_MHZ))
    k = a.relogio // TAXA_MHZ
    if k < 3:
        raise SystemExit("cross_sample precisa de K >= 3: --relogio de %d MHz ou mais" % (3 * TAXA_MHZ))
    pasta_rede = pathlib.Path(a.rede).resolve()
    rede = json.load(open(pasta_rede / "rede_fixa.json", encoding="utf-8"))
    camadas = rede["camadas"]
    w, c = stream.input_shape(camadas[0])
    if w < 2 or c != 1:
        raise SystemExit("%s: a primeira camada tem de ser uma conv1D de um canal, uma amostra por cruzamento"
                         % mostra(pasta_rede))
    # a tile_cnn guarda o nome de antes
    nome = ("hits_stream_k%d" % k if pasta_rede == base.REDE.resolve()
            else "hits_stream_%s_k%d" % (pasta_rede.name, k))
    destino = pathlib.Path(a.saida).resolve() if a.saida else GERADO / nome
    clear_output(destino)
    destino = pasta_saida(destino, destino.name)
    # o circuito de fluxo, escrito pelo siena na própria pasta; o testbench dele, com janelas sintéticas, sai
    _, formas, previsto = stream.write(pasta_rede, k, a.relogio, TAXA_MHZ, a.multiplica, 1, out=destino)
    for f in ("stream_tb.v", "stream_x.hex", "stream_y.hex"):
        (destino / f).unlink(missing_ok=True)
    fa = rede["fracao_ativacoes"]
    xb = camadas[0]["bits_entrada"]
    sb = xb - fa
    yb = camadas[-1]["bits_saida"]
    mult = sum(nm * np_ for nm, np_ in formas)
    plano = stream.describe(formas)

    fontes = base.copia_hits(destino, a.forma) + base.copia_modulos(destino, MODULOS)
    ncruz = a.orbitas * 3564
    (destino / (nome + ".v")).write_text(topo(nome, pasta_rede.name, a, k, xb, yb, sb, fa, mult, plano), encoding="utf-8")
    (destino / "hits_stream_tb.v").write_text(testbench(nome, ncruz, k, xb, yb, sb), encoding="utf-8")
    fecha_projeto(destino, fontes + ["net.v", nome + ".v"], nome, "hits_stream_tb.v")
    commit = base.commit_hits()
    marca = le_marca(destino)
    marca["generated"] = {"by": "experiments/hits_online/hits_stream.py", "network": a.rede,
                          "interval": k, "clock_mhz": a.relogio,
                          "multipliers": mult, "plan": plano, "multiply": a.multiplica,
                          "predicted_latency": previsto, "hits_commit": commit, "occupancy": a.ocupacao,
                          "pedestal": a.pedestal, "crossings": ncruz, "shaper": a.forma,
                          "top": nome, "testbench": "hits_stream_tb.v"}
    grava_marca(destino, marca)
    return destino, rede, k, mult, plano, previsto, commit


# ---------------------------------------------------------------- o modelo de referência em numpy

def camada_np(X, c):
    """reference.camada para um lote de janelas (linhas de X), com inteiros de 64 bits"""
    ba, bs = c["bits_acc"], c["bits_saida"]
    pre = c.get("preenche", 0)
    X = X[:, :ativacoes_lidas(c)]
    if pre:
        X = np.pad(X, ((0, 0), (pre, pre)))
    W = np.array(c["pesos"], dtype=np.int64)
    saidas = []
    for p in range(c.get("posicoes", 1)):
        ini = p * c.get("passo", 0)
        b = np.array(c["vies"][p] if c.get("vies_por_posicao") else c["vies"], dtype=np.int64)
        acc = X[:, ini:ini + c["entradas"]] @ W.T + b
        lim = 1 << (ba - 1)
        if (acc < -lim).any() or (acc >= lim).any():
            raise SystemExit("o acumulador de %s estourou %d bits numa janela do HITS" % (c["nome"], ba))
        acc = acc >> c["desloca"]                      # aritmético: arredonda para menos infinito, como o Python
        if c["relu"]:
            acc = np.maximum(acc, 0)
        lim = 1 << (bs - 1)
        saidas.append(np.clip(acc, -lim, lim - 1))
    return np.concatenate(saidas, axis=1)


def rede_np(X, camadas):
    a = X
    for c in camadas:
        a = camada_np(a, c)
    return a


# ---------------------------------------------------------------- análise

def analisa(destino, rede, k, previsto, a):
    camadas = rede["camadas"]
    fa = rede["fracao_ativacoes"]
    escala = 1 << fa
    xb = camadas[0]["bits_entrada"]
    sb = xb - fa
    bc = np.loadtxt(destino / "bc.txt", dtype=np.int64, ndmin=2)
    ent = np.loadtxt(destino / "entradas.txt", dtype=np.int64, ndmin=2)
    sai = np.loadtxt(destino / "saidas.txt", dtype=np.int64, ndmin=2)
    hit, eng, amo = bc[:, 0], bc[:, 1], bc[:, 3]
    r = {"cruzamentos": len(bc), "acertos": int(hit.sum()), "entradas": len(ent), "saidas": len(sai)}

    # 1. o ritmo e a latência
    dx, dy = np.diff(ent[:, 0]), np.diff(sai[:, 0])
    r["intervalo_entradas"] = [int(dx.min()), int(dx.max())]
    r["intervalo_saidas"] = [int(dy.min()), int(dy.max())]
    r["latencia"] = int(sai[0, 0] - ent[0, 0])
    r["latencia_prevista"] = previsto

    # 2. a palavra de cada entrada é a amostra de qual cruzamento
    lim = 1 << (sb - 1)
    x_hits = np.clip(amo - a.pedestal, -lim, lim - 1) * escala
    x = ent[:, 1]
    desloc = None
    for d in range(-3, 4):
        i = np.arange(len(x))
        ok = (i + d >= 0) & (i + d < len(x_hits))
        if ok.sum() > len(x) - 8 and (x[ok] == x_hits[i[ok] + d]).all():
            desloc = d
            break
    if desloc is None:
        raise SystemExit("as entradas da rede não são as amostras do HITS em ordem")
    r["entrada_i_eh_cruzamento_i_mais"] = desloc

    # 3. bit a bit: a saída j é a rede na janela das entradas j-W+1 a j (zeros antes da primeira)
    ni, _ = stream.input_shape(camadas[0])          # as amostras da janela, W (7 na tile_cnn)
    xp = np.concatenate([np.zeros(ni - 1, dtype=np.int64), x])
    J = np.lib.stride_tricks.sliding_window_view(xp, ni)[:len(sai)]
    ref = rede_np(J, camadas)[:, 0]
    amostra = range(0, len(J), max(1, len(J) // 300))           # a cópia em numpy contra o modelo
    for j in amostra:
        v = list(int(t) for t in J[j])
        for c in camadas:
            v = passa_camada(v, c)
        if v[0] != ref[j]:
            raise SystemExit("o modelo em numpy difere do de referência na janela %d" % j)
    r["janelas_conferidas_contra_o_modelo_em_python"] = len(amostra)
    erros = int((ref != sai[:, 1]).sum())
    r["erros_bit_a_bit"] = erros

    # 4. a amplitude contra a verdade
    h_adc, n_iso = base.resposta(list(hit), list(eng), list(amo - a.pedestal), 1.0)
    pico = int(np.argmax(h_adc))
    forma = np.array([h_adc[pico + d] if 0 <= pico + d < len(h_adc) else 0.0
                      for d in range(-(ni // 2), ni - ni // 2)])
    altura = forma[ni // 2]
    r.update(pico_cruzamentos=pico, altura_pico=float(altura), acertos_isolados=n_iso,
             forma_hits=[round(float(v / altura), 4) for v in forma])
    j = np.arange(len(sai))
    centro = j - (ni // 2) + desloc                 # o cruzamento da amostra central da janela j
    origem = centro - pico                          # o cruzamento do acerto com pico nesse centro
    ok = (j >= ni - 1) & (origem >= 0) & (origem < len(eng))
    verdade = np.where(ok, eng[np.clip(origem, 0, len(eng) - 1)], 0).astype(float)
    janela = J.astype(float) / escala
    est = {"cnn": sai[:, 1] / escala,
           "amostra_central": janela[:, ni // 2] / altura,
           "ajuste_forma_hits": janela @ forma / (forma @ forma)}

    def resumo(sel):
        out = {"n": int(sel.sum())}
        for n, e in est.items():
            d = e[sel] - verdade[sel]
            out[n] = {"media": float(d.mean()), "dp": float(d.std()), "rms": float(np.sqrt((d ** 2).mean()))}
        return out
    r["com_acerto"] = resumo(ok & (verdade > 0))
    r["todos_os_cruzamentos"] = resumo(ok)
    return r


# ---------------------------------------------------------------- relatório

def grava(nome, a, r, k, mult, plano, previsto, commit):
    dados = json.loads(SAIDA_JSON.read_text(encoding="utf-8")) if SAIDA_JSON.exists() else {}
    dados[nome] = {"parametros": vars(a), "hits_commit": commit, "K": k, "multiplicadores": mult, "plano": plano,
                   "latencia_prevista": previsto, "resultado": r}
    base.RESULTADOS.mkdir(exist_ok=True)
    SAIDA_JSON.write_text(json.dumps(dados, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tabela(dados)


def tabela(dados):
    def md(s):
        return "%.1f / %.1f" % (s["media"], s["dp"])

    linhas = ["# O HITS ligado direto ao circuito de fluxo de uma rede", "",
              "Escrito por experiments/hits_online/hits_stream.py. Sem processador e sem gatilho: o HITS dá uma",
              "amostra por cruzamento a 40 MHz, cross_sample a leva ao relógio rápido (K vezes 40 MHz) e o circuito",
              "do modo stream do siena dá uma amplitude por amostra. Tudo em simulação; nenhum relógio foi medido,",
              "e o circuito de fluxo nunca passou por posicionamento e roteamento.", "",
              "Erro da amplitude em contagens do ADC, contra a energia do acerto do HITS cujo pico é a amostra",
              "central da janela (zero quando não há). \"Com acerto\": só as janelas com acerto no centro. \"Todos\":",
              "todos os cruzamentos, como o artigo da CNN conta (janelas de passo 1). As redes de",
              "experiments/redes_pequenas têm pesos aleatórios: nelas valem o ritmo, a latência e o bit a bit,",
              "e as colunas de erro não medem nada.", "",
              "| rodada | rede | pulso | relógio (MHz) | K | multiplicadores | ocupação | cruzamentos | saídas "
              "| erros bit a bit | intervalo das saídas | latência (prevista) | com acerto: rede | amostra central "
              "| ajuste à forma | todos, RMS: rede / central / ajuste |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, d in dados.items():
        p, x = d["parametros"], d["resultado"]
        ca, to = x["com_acerto"], x["todos_os_cruzamentos"]
        iy = x["intervalo_saidas"]
        linhas.append("| %s | %s | %s | %d | %d | %d | %d | %d | %d | %d | %s | %d (%d) | %s | %s | %s "
                      "| %.1f / %.1f / %.1f |" % (
            n, pathlib.Path(p.get("rede", "networks/tile_cnn")).name, p["forma"], p["relogio"], d["K"], d["multiplicadores"], p["ocupacao"], x["cruzamentos"],
            x["saidas"], x["erros_bit_a_bit"], ("%d" % iy[0]) if iy[0] == iy[1] else "%d a %d" % tuple(iy),
            x["latencia"], x["latencia_prevista"], md(ca["cnn"]), md(ca["amostra_central"]),
            md(ca["ajuste_forma_hits"]), to["cnn"]["rms"], to["amostra_central"]["rms"],
            to["ajuste_forma_hits"]["rms"]))
    linhas += ["", "Média / desvio nas colunas \"com acerto\". A ocupação é em 1/65536 dos cruzamentos cheios",
               "(a máscara do HITS tem 2340 de 3564). Os multiplicadores são a conta do planejador de",
               "siena/dataflow_stream.py, com os produtos que caem no preenchimento."]
    SAIDA_MD.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--rede", default="networks/tile_cnn", help="a pasta da rede, com rede_fixa.json")
    p.add_argument("--relogio", type=int, default=200, help="o relógio rápido em MHz, múltiplo de 40 (K = relogio / 40)")
    p.add_argument("--multiplica", choices=["dsp", "lut"], default="dsp", help="os produtos em DSP ou em lógica")
    p.add_argument("--ocupacao", type=int, default=33, help="ocupação do HITS, em 1/65536 dos cruzamentos cheios")
    p.add_argument("--orbitas", type=int, default=10, help="órbitas simuladas (3564 cruzamentos cada)")
    p.add_argument("--pedestal", type=int, default=30, help="pedestal do HITS, em contagens do ADC")
    p.add_argument("--forma", choices=sorted(base.FORMAS), default="fenics", help="o pulso do HITS")
    p.add_argument("--nome", default=None, help="nome da rodada na tabela (padrão: o da pasta)")
    p.add_argument("--saida", default=None, help="pasta gerada (padrão: build/hits_stream_kK)")
    p.add_argument("--icarus", action="store_true", help="simular com o Icarus (padrão: o Verilator, se houver)")
    a = p.parse_args()

    destino, rede, k, mult, plano, previsto, commit = gera(a)
    print("gerado     %s (HITS %s, K = %d a %d MHz, %d multiplicadores: %s; latência prevista %d ciclos)"
          % (mostra(destino), commit or "?", k, a.relogio, mult, plano, previsto))
    # o circuito de fluxo tem milhares de multiplicadores trabalhando a cada ciclo: o Verilator, se houver
    usa = "icarus" if a.icarus or not simulate.tools.find("verilator", required=False) else "verilator"
    simulate.engine_for = lambda folder, wave=False: usa
    motor, texto = simulate.simulate(destino)
    m = re.search(r"hits_stream_tb: done[^\n]*", texto)
    if not m:
        print(texto[-3000:])
        raise SystemExit("a simulação não terminou")
    print("simulado   %s (%s)" % (m.group(0), motor))
    r = analisa(destino, rede, k, previsto, a)
    grava(a.nome or destino.name, a, r, k, mult, plano, previsto, commit)
    print(json.dumps(r, indent=1, ensure_ascii=False))
    print("tabela     %s" % mostra(SAIDA_MD))


if __name__ == "__main__":
    main()
