"""O gráfico da demonstração: ciclos por jato do jet tagger contra o custo de cada circuito.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with matplotlib python experiments/grafico.py

Lê results/dedicado.md (ciclos medidos em simulação), results/sapho.json e
results/sintese.json (LUTs do Yosys) e grava results/latencia_custo.png e
.svg. Nenhum número é digitado aqui. Dois painéis com o mesmo eixo vertical:

  esquerda  ciclos contra multiplicadores: o botão, com todos os pontos
            simulados das duas formas do circuito dedicado, e o SAPHO, que
            tem um multiplicador. O alkaid não tem multiplicadores e não
            entra neste painel.
  direita   ciclos contra LUTs: só os pontos sintetizados, com o SAPHO e o
            alkaid.

A reta cinza de cada painel passa pelo circuito em série com um MAC e marca
o custo vezes ciclos constante: abaixo dela um circuito rende mais por
multiplicador (ou por LUT) que aquele ponto, acima rende menos.

Os eixos são em ciclos e em LUTs: não há frequência nem área do Quartus, e
LUTs não contam os blocos DSP nem os de memória (estão em results/sintese.md).
"""
import json
import pathlib
import sys
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
MEDIDAS = MEDIDAS
REDE = "jet_tagger"

# cores: as três primeiras da paleta categórica, que passam na conferência de
# daltonismo com todos os pares; o alkaid, de fora, vai em cinza
SERIE, CAMADAS, SAPHO, FORA = "#257de0", "#f47230", "#00b894", "#666666"
TINTA, TINTA2, GRADE, EIXO = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def tabela(texto, titulo):
    """as linhas da tabela markdown que vem depois do título dado"""
    trecho = texto.split(titulo, 1)[1]
    trecho = trecho.split("\n## ", 1)[0]
    linhas = [l for l in trecho.splitlines() if l.startswith("|") and not l.startswith("|---")]
    return [[c.strip() for c in l.strip("|").split("|")] for l in linhas[1:]]


def dados():
    ded = (MEDIDAS / "dedicado.md").read_text()
    # multiplicadores -> ciclos medidos em simulação
    camadas = {int(l[1]): int(l[4]) for l in tabela(ded, "## Em camadas") if l[0] == REDE}
    serie = {int(l[1]): int(l[4]) for l in tabela(ded, "## Em série") if l[0] == REDE and l[2] == "não"}
    sapho = {n: v["latencia"] for n, v in json.load(open(MEDIDAS / "sapho.json")).items() if v["rede"] == REDE}
    luts = {"serie": {}, "camadas": {}, "sapho": {}, "alkaid": None}
    for secao, rotulo, proprias, contagem in json.load(open(MEDIDAS / "sintese.json")):
        if not isinstance(contagem[0], int):
            continue
        m = re.fullmatch(r"%s, (\d+) MACs" % REDE, rotulo)
        if secao == "serie" and m:
            luts["serie"][int(m.group(1))] = (contagem[0], int(proprias[1]))
        m = re.fullmatch(r"%s, botão (\d+)" % REDE, rotulo)
        if secao == "dedicado" and m:
            luts["camadas"][int(m.group(1))] = (contagem[0], int(proprias[1]))
        if secao == "sapho" and rotulo in sapho:
            luts["sapho"][rotulo] = (contagem[0], sapho[rotulo])
        if secao == "alkaid" and rotulo == REDE:
            luts["alkaid"] = (contagem[0], int(proprias[1]))
    # a síntese e a simulação têm que contar a mesma latência
    for m, (_, lat) in luts["serie"].items():
        assert serie[m] == lat, ("série", m, serie[m], lat)
    for m, (_, lat) in luts["camadas"].items():
        assert camadas[m] == lat, ("camadas", m, camadas[m], lat)
    return serie, camadas, sapho, luts


def milhar(v, _=None):
    """rótulo de eixo: 300, 1 mil, 30 mil"""
    if v >= 1000:
        return ("%g mil" % (v / 1000)).replace(".", ",")
    return "%g" % v


def inteiro(v, _=None):
    """o número inteiro, com espaço de milhar de 10 mil para cima: 4288, 66 644"""
    return "%d" % v if v < 10000 else ("{:,}".format(int(v))).replace(",", " ")


def eixos(ax, xs, titulo, formato=milhar):
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.xaxis.set_major_locator(FixedLocator(xs))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(formato))
    ax.yaxis.set_major_formatter(FuncFormatter(milhar))
    ax.grid(True, which="major", color=GRADE, linewidth=1)
    ax.set_axisbelow(True)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    for lado in ("bottom", "left"):
        ax.spines[lado].set_color(EIXO)
    ax.tick_params(colors=TINTA2, labelsize=10, length=0, pad=6)
    ax.set_xlabel(titulo, color=TINTA2, fontsize=10.5, labelpad=8)


def linha(ax, pontos, cor, nome, marca="o"):
    xs, ys = zip(*sorted(pontos))
    return ax.plot(xs, ys, color=cor, linewidth=2, marker=marca, markersize=9, markeredgecolor="white",
                   markeredgewidth=2, solid_capstyle="round", solid_joinstyle="round", label=nome, zorder=3)[0]


def soltos(ax, pontos, cor, nome, marca):
    xs, ys = zip(*pontos)
    return ax.plot(xs, ys, color=cor, linestyle="none", marker=marca, markersize=10, markeredgecolor="white",
                   markeredgewidth=2, label=nome, zorder=4)[0]


def rotulo(ax, x, y, texto, dx=8, dy=0, lado="left", alt="center"):
    ax.annotate(texto, (x, y), xytext=(dx, dy), textcoords="offset points", color=TINTA, fontsize=9.5,
                ha=lado, va=alt, zorder=5)


def referencia(ax, x0, y0, x1, x2):
    """a reta de custo vezes ciclos constante que passa por (x0, y0), de x1 a x2"""
    return ax.plot([x1, x2], [x0 * y0 / x1, x0 * y0 / x2], color="#9a9a9a", linewidth=1, zorder=1,
                   label="custo × ciclos constante, a partir da série com 1 MAC")[0]


def main():
    serie, camadas, sapho, luts = dados()
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["svg.fonttype"] = "none"
    fig, (a, b) = plt.subplots(1, 2, figsize=(12.5, 6.4), sharey=True, dpi=160)
    fig.subplots_adjust(left=0.075, right=0.985, top=0.80, bottom=0.215, wspace=0.07)

    # esquerda: o botão
    eixos(a, [1, 4, 16, 64, 256, 1024, 4096], "multiplicadores do circuito", inteiro)
    a.set_ylabel("ciclos por jato", color=TINTA2, fontsize=10.5, labelpad=8)
    lr = referencia(a, 1, serie[1], 1, 4256)
    ls = linha(a, serie.items(), SERIE, "dedicado em série")
    lc = linha(a, camadas.items(), CAMADAS, "dedicado em camadas")
    lp = soltos(a, [(1, sapho[REDE + "_laco"]), (1, sapho[REDE + "_dirac"])], SAPHO, "SAPHO, em C±", "s")
    rotulo(a, 1, sapho[REDE + "_laco"], "SAPHO em laço, %s" % inteiro(sapho[REDE + "_laco"]), dx=10)
    rotulo(a, 1, sapho[REDE + "_dirac"], "SAPHO em Dirac, %s" % inteiro(sapho[REDE + "_dirac"]), dx=10)
    rotulo(a, 1, serie[1], "série com 1 MAC, %d" % serie[1], dx=10, dy=9, alt="bottom")
    mc = max(camadas)
    rotulo(a, mc, camadas[mc], "com %d, %d ciclos" % (mc, camadas[mc]), dx=10, dy=-10, lado="right", alt="top")
    a.set_xlim(0.6, 7500)
    a.set_title("O botão: mais multiplicadores, menos ciclos (simulação)", loc="left", color=TINTA,
                fontsize=11, pad=10)

    # direita: o custo em LUTs
    eixos(b, [300, 1000, 3000, 10000, 30000, 100000], "LUTs (síntese no Yosys, Cyclone V)")
    x1, y1 = luts["serie"][1]
    referencia(b, x1, y1, x1, 200000)
    linha(b, luts["serie"].values(), SERIE, "dedicado em série")
    linha(b, luts["camadas"].values(), CAMADAS, "dedicado em camadas")
    soltos(b, list(luts["sapho"].values()), SAPHO, "SAPHO, em C±", "s")
    la = soltos(b, [luts["alkaid"]], FORA, "alkaid", "D")
    xl = max(v[0] for n, v in luts["sapho"].items() if "laco" in n)
    xd = max(v[0] for n, v in luts["sapho"].items() if "dirac" in n)
    rotulo(b, xl, sapho[REDE + "_laco"], "SAPHO em laço (palavra de 27 e de 32 bits)", dx=10)
    rotulo(b, xd, sapho[REDE + "_dirac"], "SAPHO em Dirac", dx=10)
    rotulo(b, x1, y1, "série com 1 MAC", dx=10, dy=6, alt="bottom")
    xs, ys = luts["serie"][max(luts["serie"])]
    rotulo(b, xs, ys, "série com %d MACs, %d ciclos" % (max(luts["serie"]), ys), dx=6, dy=10, alt="bottom")
    xc, yc = luts["camadas"][min(luts["camadas"])]
    rotulo(b, xc, yc, "camadas com %d" % min(luts["camadas"]), dx=10, dy=4)
    xc, yc = luts["camadas"][max(luts["camadas"])]
    rotulo(b, xc, yc, "camadas com %d, %d ciclos" % (max(luts["camadas"]), yc), dx=-12, dy=-9, lado="right",
           alt="top")
    xa, ya = luts["alkaid"]
    rotulo(b, xa, ya, "alkaid, %d ciclos" % ya, dx=-10, dy=0, lado="right")
    b.set_xlim(200, 230000)
    b.set_ylim(6, 150000)
    b.yaxis.set_major_locator(FixedLocator([10, 100, 1000, 10000, 100000]))
    b.set_title("O custo: os mesmos circuitos contra as LUTs que ocupam", loc="left", color=TINTA,
                fontsize=11, pad=10)

    fig.text(0.075, 0.955, "Jet tagger (4256 pesos): de %s ciclos no SAPHO a %d no circuito dedicado"
             % (inteiro(sapho[REDE + "_laco"]), min(camadas.values())),
             color=TINTA, fontsize=14.5, fontweight="bold", ha="left", va="center")
    fig.text(0.075, 0.905, "Todos os pontos dão as mesmas saídas do modelo de referência, bit a bit. "
             "Para baixo e para a esquerda é melhor. Escalas logarítmicas.",
             color=TINTA2, fontsize=10.5, ha="left", va="center")
    fig.legend(handles=[ls, lc, lp, la, lr], loc="lower left", bbox_to_anchor=(0.068, 0.088), ncol=5,
               frameon=False, fontsize=10, labelcolor=TINTA2, handlelength=2.2, columnspacing=2.0)
    fig.text(0.075, 0.048, "Ciclos medidos em simulação, não tempo: a frequência de cada circuito não foi medida. "
             "LUTs do Yosys, sem os blocos DSP e de memória (results/sintese.md).\n"
             "O alkaid não usa multiplicadores e só aparece à direita. Os pontos de 1064, 2128 e 4256 "
             "multiplicadores não foram sintetizados e só aparecem à esquerda.",
             color=TINTA2, fontsize=8.8, ha="left", va="center", linespacing=1.5)

    for ext in ("png", "svg"):
        fig.savefig(MEDIDAS / ("latencia_custo." + ext), facecolor="white")
    print("escrito results/latencia_custo.png e .svg")


if __name__ == "__main__":
    main()
