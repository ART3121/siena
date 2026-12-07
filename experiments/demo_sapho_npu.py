"""O SAPHO com a NPU no link: gera, simula e mede os ciclos de cada conjunto.

Uso, da raiz do projeto:

    python3 experiments/demo_sapho_npu.py [--jatos N]

Para cada conjunto de CONJUNTOS, gera_sapho_npu.py escreve o programa do
processador, a rede e o testbench, a AURORA compila o programa com o YANC e
simula tudo junto com o Verilator (aurora sim --fast), e o testbench confere
as saídas contra o modelo de referência e conta os ciclos. Grava
results/sapho_npu.md e results/sapho_npu.json (de onde sintetiza.py tira a
latência).

A tabela põe ao lado os ciclos do SAPHO fazendo a rede sozinho, em C±: os do
jet tagger são os de results/sapho.json (demo_sapho.py); os da CNN são os do
artigo do ENMC, que este projeto não mediu.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from gera_sapho_npu import gera  # noqa: E402

from caminhos import RAIZ, PROJETO, RTL, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, NUCLEO_NPU, NUCLEO_DENSA, ADAPTADOR_LINK, rel, mostra  # noqa: E402,F401
SAIDA = MEDIDAS / "sapho_npu.md"
GUARDADO = MEDIDAS / "sapho_npu.json"

# rede, MACs da NPU, programa sem laço
CONJUNTOS = [
    ("jet_tagger", 1, False),
    ("jet_tagger", 16, False),
    ("jet_tagger", 64, False),
    ("jet_tagger", 64, True),
    ("tile_cnn", 1, False),
    ("tile_cnn", 16, False),
]

# ciclos do SAPHO sozinho que não foram medidos aqui: rede -> (ciclos, de onde vêm)
DE_FORA = {"tile_cnn": (432677, "artigo do ENMC, em ponto flutuante")}


def aurora(*args):
    r = subprocess.run(["aurora"] + list(args), cwd=PROJETO, capture_output=True, text=True)
    return r.stdout + r.stderr


def simula(destino):
    tb = rel(destino / "sapho_npu_tb.v")
    texto = aurora("sim", tb, "--fast", "--timeout", "1800")
    # a AURORA põe no projeto todo testbench que simula: este sai de novo
    aurora("remove", tb)
    m = re.search(r"sapho_npu_tb: PASSED, (\d+) vectors and (\d+) corner, latency of (\d+) to (\d+) cycles "
                  r"\(delivery (\d+), network (\d+), return (\d+)\), one vector every (\d+) to (\d+) cycles", texto)
    return m, texto[-1500:]


def tamanho(nome):
    """instruções e palavras de dados do programa, de app_log.txt"""
    log = (PROJETO / nome / nome / "app_log.txt").read_text()
    return [int(re.search(r"^%s (\d+)" % k, log, re.M).group(1)) for k in ("n_ins", "n_dat")]


def sozinho(rede):
    """os ciclos do SAPHO fazendo a rede em C±: (menor, maior, de onde vêm), ou None"""
    if rede in DE_FORA:
        return DE_FORA[rede][0], DE_FORA[rede][0], DE_FORA[rede][1]
    arq = MEDIDAS / "sapho.json"
    medido = json.load(open(arq)) if arq.exists() else {}
    lat = [m["latencia"] for m in medido.values() if m["rede"] == rede]
    return (min(lat), max(lat), "results/sapho.md") if lat else None


def faixa(a, b, forma="%s"):
    return forma % a if a == b else "%s a %s" % (forma % a, forma % b)


def main():
    args = argparse.ArgumentParser(description="o SAPHO com a NPU no link, com os ciclos contados")
    args.add_argument("--jatos", type=int, help="vetores de teste por conjunto (sem isto, todos)")
    a = args.parse_args()
    linhas = ["| rede | MACs | processador | palavra | instruções | palavras de dados | latência (ciclos) | entrega | rede | devolução | NPU sem o processador | SAPHO sozinho | vezes menos ciclos | erros |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    guardado, falhou = {}, False
    for rede, mult, sem_laco in CONJUNTOS:
        g = gera(REDES / rede, mult, None, a.jatos, sem_laco)
        m, texto = simula(g["destino"])
        if not m:
            falhou = True
            print("FALHOU: %s\n%s" % (g["nome"], texto))
            linhas.append("| %s | %d | %s | %d | ? | ? | ? | ? | ? | ? | %d | ? | ? | FALHOU |"
                          % (rede, g["npu"]["NM"], g["proc"], g["bits"], g["previsto"]))
            continue
        vetores, cantos, lmin, lmax, entrega, na_rede, devolve, pmin, pmax = [int(x) for x in m.groups()]
        ins, dat = tamanho(g["proc"])
        guardado[g["nome"]] = {"rede": rede, "mult": g["npu"]["NM"], "sem_laco": sem_laco,
                               "processador": g["proc"], "bits": g["bits"],
                               "instrucoes": ins, "dados": dat, "latencia": lmax, "entrega": entrega,
                               "na_rede": na_rede, "devolucao": devolve, "intervalo": pmax,
                               "npu": g["previsto"], "vetores": vetores, "cantos": cantos}
        s = sozinho(rede)
        linhas.append("| %s | %d | %s | %d | %d | %d | %s | %d | %d | %d | %d | %s | %s | 0 |" % (
            rede, g["npu"]["NM"], g["proc"], g["bits"], ins, dat, faixa(lmin, lmax), entrega, na_rede, devolve,
            g["previsto"], "%s (%s)" % (faixa(s[0], s[1]), s[2]) if s else "?",
            faixa(s[0] / lmax, s[1] / lmax, "%.1f") if s else "?"))
        print("%-28s %3d instruções, latência %s (entrega %d, rede %d, devolução %d): passou (%d vetores e %d cantos)"
              % (g["nome"], ins, faixa(lmin, lmax), entrega, na_rede, devolve, vetores, cantos), flush=True)
    # o testbench padrão do projeto de volta
    aurora("sim", "tb/npu_tb.v", "--timeout", "600")
    SAIDA.parent.mkdir(exist_ok=True)
    texto = ["# O SAPHO com a NPU no link", "",
             "Escrito por experiments/demo_sapho_npu.py. Em cada conjunto, um processador SAPHO lê a janela em",
             "`in(0)`, entrega à NPU pelo link 0 (`toma_sync`), pega as saídas (`cade_sync`) e escreve em",
             "`out(0)`; entre os dois fica rtl/adapters/link_sapho.v. O testbench de build/sapho_NOME/",
             "confere as saídas contra o modelo de referência e conta os ciclos. A latência vai do ciclo em",
             "que o programa pede a primeira entrada ao ciclo em que entrega a última saída, e sai em três",
             "trechos: a entrega (até a NPU receber a última entrada), a rede (daí ao fim da NPU) e a",
             "devolução (daí à última saída). \"NPU sem o processador\" é a latência do circuito da rede com",
             "as entradas chegando uma por ciclo. \"SAPHO sozinho\" são os ciclos do processador fazendo a",
             "rede em C±, e a última coluna divide esses ciclos pela latência do conjunto. O processador",
             "de nome _semlaco tem o programa sem laço: uma linha por palavra que cruza o link.", ""]
    SAIDA.write_text("\n".join(texto + linhas) + "\n")
    json.dump(guardado, open(GUARDADO, "w"), ensure_ascii=False, indent=1)
    print("escrito", mostra(SAIDA))
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
