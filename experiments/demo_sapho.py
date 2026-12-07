"""A rede em C± no SAPHO: gera, simula e mede os ciclos de cada processador.

Uso, da raiz do projeto:

    python3 experiments/demo_sapho.py [--jatos N]

Para cada processador de SAPHOS, gera_sapho.py escreve o programa e o
testbench, a AURORA compila com o YANC e simula com o Verilator
(aurora sim --fast), e o testbench confere as saídas contra o modelo de
referência e conta os ciclos de cada jato. Grava results/sapho.md e
results/sapho.json (de onde sintetiza.py tira a latência).

No fim, o testbench do YANC de cada processador fica com clocks para dois
jatos (aurora proc set --clocks), para `aurora sim -p NOME` mostrar saídas.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from gera_sapho import gera  # noqa: E402

from caminhos import RAIZ, PROJETO, RTL, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, NUCLEO_NPU, NUCLEO_DENSA, ADAPTADOR_LINK, rel, mostra  # noqa: E402,F401
SAIDA = MEDIDAS / "sapho.md"
GUARDADO = MEDIDAS / "sapho.json"

# rede, forma, palavra
SAPHOS = [
    ("jet_tagger", "laco", 32),
    ("jet_tagger", "dirac", 32),
    ("jet_tagger", "laco", 27),
    ("jet_tagger", "dirac", 27),
]


def aurora(*args):
    r = subprocess.run(["aurora"] + list(args), cwd=PROJETO, capture_output=True, text=True)
    return r.stdout + r.stderr


def simula(destino):
    tb = rel(destino / "sapho_tb.v")
    texto = aurora("sim", tb, "--fast", "--timeout", "1800")
    # a AURORA põe no projeto todo testbench que simula: este sai de novo
    aurora("remove", tb)
    m = re.search(r"sapho_tb: PASSED, (\d+) samples, latency of (\d+) to (\d+) cycles, one sample every (\d+) to (\d+) cycles; "
                  r"(\d+) corner vectors, latency of (\d+) to (\d+) cycles", texto)
    return m, texto[-1500:]


def tamanho(nome):
    """instruções e palavras de dados do programa, de app_log.txt"""
    log = (PROJETO / nome / nome / "app_log.txt").read_text()
    return [int(re.search(r"^%s (\d+)" % k, log, re.M).group(1)) for k in ("n_ins", "n_dat")]


def faixa(a, b):
    return a if a == b else "%s a %s" % (a, b)


def main():
    args = argparse.ArgumentParser(description="a rede em C± no SAPHO, com os ciclos contados")
    args.add_argument("--jatos", type=int, help="jatos de teste por processador (sem isto, todos)")
    a = args.parse_args()
    linhas = ["| processador | forma | palavra | instruções | palavras de dados | latência (ciclos) | um jato a cada | ciclos por produto | latência nos cantos | erros |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    guardado, falhou = {}, False
    for rede, forma, bits in SAPHOS:
        g = gera(REDES / rede, forma, bits, a.jatos)
        m, texto = simula(g["destino"])
        if not m:
            falhou = True
            print("FALHOU: %s\n%s" % (g["nome"], texto))
            linhas.append("| %s | %s | %d | ? | ? | ? | ? | ? | ? | FALHOU |" % (g["nome"], forma, bits))
            continue
        jatos, lmin, lmax, pmin, pmax, cantos, cmin, cmax = m.groups()
        ins, dat = tamanho(g["nome"])
        guardado[g["nome"]] = {"rede": rede, "forma": forma, "bits": bits, "instrucoes": ins, "dados": dat,
                               "latencia": int(lmax), "intervalo": int(pmax), "jatos": int(jatos)}
        linhas.append("| %s | %s | %d | %d | %d | %s | %s | %.1f | %s | 0 |" % (
            g["nome"], forma, bits, ins, dat, faixa(lmin, lmax), faixa(pmin, pmax),
            int(lmax) / g["produtos"], faixa(cmin, cmax)))
        print("%-22s %5d instruções, latência %s, um jato a cada %s, cantos %s: passou (%s jatos e %s cantos)"
              % (g["nome"], ins, faixa(lmin, lmax), faixa(pmin, pmax), faixa(cmin, cmax), jatos, cantos), flush=True)
        aurora("proc", "set", g["nome"], "--clocks", str(2 * int(pmax) + 100))
    # o testbench padrão do projeto de volta
    aurora("sim", "tb/npu_tb.v", "--timeout", "600")
    SAIDA.parent.mkdir(exist_ok=True)
    texto = ["# A rede em C± no SAPHO", "",
             "Escrito por experiments/demo_sapho.py. Cada processador roda a rede inteira em C±, compilado pelo",
             "YANC do bundle da AURORA, e é simulado com o testbench de build/sapho_NOME/, que confere as",
             "saídas contra o modelo de referência e conta os ciclos. A latência vai do ciclo em que o",
             "programa pede a primeira entrada ao ciclo em que entrega a última saída. Os vetores de canto",
             "vêm depois dos jatos e servem para a saturação acontecer; o tempo deles sai à parte.", ""]
    SAIDA.write_text("\n".join(texto + linhas) + "\n")
    json.dump(guardado, open(GUARDADO, "w"), ensure_ascii=False, indent=1)
    print("escrito", mostra(SAIDA))
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
