"""Gira o botão de multiplicadores: gera e confere o circuito dedicado de várias redes.

Uso, da raiz do projeto:

    python3 experiments/demo_dedicado.py [--jatos N]

Para cada rede e cada número de multiplicadores abaixo: gera_dedicado escreve
o circuito em build/, `aurora sim` roda o testbench gerado, e o resultado
vai para results/dedicado.md, ao lado dos ciclos da mesma rede na NPU.

No fim o testbench do projeto fica sem escolha: `aurora sim tb/npu_tb.v` o
põe de volta.
"""
import argparse
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from gera_dedicado import ciclos, descreve, gera, gera_serie

from caminhos import RAIZ, PROJETO, RTL, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, NUCLEO_NPU, NUCLEO_DENSA, ADAPTADOR_LINK, rel, mostra  # noqa: E402,F401
SAIDA = MEDIDAS / "dedicado.md"

# rede e os valores do botão; o maior que adianta é o número de produtos da rede
BOTOES = [
    ("jet_linear", [1, 2, 3, 5, 20, 80]),
    ("jet_mlp_b", [3, 8, 16, 53, 200, 1104]),
    ("jet_tagger", [4, 8, 16, 32, 64, 133, 266, 532, 1064, 2128, 4256]),
    ("jet_podada", [4, 133]),
    ("jet_norm_lote", [4, 20, 133, 700]),
    ("jet_larga", [6, 32, 128, 505, 2000]),
]


# a forma em série: rede, MACs, pula pesos nulos
SERIE = [
    ("jet_linear", 1, False), ("jet_mlp_b", 1, False),
    ("jet_tagger", 1, False), ("jet_tagger", 2, False), ("jet_tagger", 4, False), ("jet_tagger", 8, False),
    ("jet_tagger", 16, False), ("jet_tagger", 32, False), ("jet_tagger", 64, False), ("jet_tagger", 1, True),
    ("jet_podada", 1, False), ("jet_podada", 1, True),
    ("jet_larga", 1, False), ("jet_larga", 8, False),
    ("jet_conv", 1, False), ("jet_conv", 8, False),
    ("tile_cnn", 1, False), ("tile_cnn", 2, False), ("tile_cnn", 4, False), ("tile_cnn", 8, False),
    ("tile_cnn", 16, False),
]


def simula(destino):
    r = subprocess.run(["aurora", "sim", rel(destino / "net_tb.v"), "--timeout", "900"],
                       cwd=PROJETO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    # a AURORA põe no projeto todo testbench que simula: este sai de novo
    subprocess.run(["aurora", "remove", rel(destino / "net_tb.v")],
                   cwd=PROJETO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"net_tb: PASSED, (\d+) samples, latency of (\d+) cycles, one sample every (\d+) cycles",
                  r.stdout + r.stderr)
    return m, (r.stdout + r.stderr)[-1500:]


def main():
    args = argparse.ArgumentParser(description="o botão de multiplicadores em várias redes")
    args.add_argument("--jatos", type=int, default=30, help="jatos de teste por circuito")
    a = args.parse_args()
    linhas = ["| rede | botão | multiplicadores por camada | latência prevista | latência medida | um jato a cada | NPU | erros |",
              "|---|---|---|---|---|---|---|---|"]
    falhou = False
    for nome, botoes in BOTOES:
        for mult in botoes:
            destino, plano, camadas = gera(REDES / nome, mult, a.jatos)
            prevista = sum(ciclos(c, f) for c, f in zip(camadas, plano))
            npu = camadas[0]["entradas"] + sum(c["entradas"] * c["saidas"] + 4 for c in camadas)
            m, texto = simula(destino)
            if not m:
                falhou = True
                print("FALHOU: %s com %d\n%s" % (nome, mult, texto))
            medida, intervalo = (m.group(2), m.group(3)) if m else ("?", "?")
            linhas.append("| %s | %d | %s | %d | %s | %s | %d | %s |" % (
                nome, mult, descreve(plano), prevista, medida, intervalo, npu, "0" if m else "FALHOU"))
            print("%-14s botão %4d: %-22s latência %6s, um jato a cada %6s  %s"
                  % (nome, mult, descreve(plano), medida, intervalo, "passou" if m else "FALHOU"), flush=True)
    serie = ["| rede | MACs | pula pesos nulos | latência prevista | latência medida | erros |",
             "|---|---|---|---|---|---|"]
    for nome, nm, esparsa in SERIE:
        destino, npu, prevista = gera_serie(REDES / nome, nm, a.jatos, esparsa)
        m, texto = simula(destino)
        if not m:
            falhou = True
            print("FALHOU: %s em série com %d\n%s" % (nome, nm, texto))
        serie.append("| %s | %d | %s | %d | %s | %s |" % (
            nome, nm, "sim" if esparsa else "não", prevista, m.group(2) if m else "?", "0" if m else "FALHOU"))
        print("%-14s em série, %2d MACs%s: latência %6s (prevista %d)  %s"
              % (nome, nm, ", esparsa" if esparsa else "", m.group(2) if m else "?", prevista,
                 "passou" if m else "FALHOU"), flush=True)
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(encoding="utf-8", data=
        "# O circuito dedicado e o botão de multiplicadores\n\n"
        "Escrito por experiments/demo_dedicado.py. Cada linha é um circuito escrito por\n"
        "tools/gera_dedicado.py e conferido bit a bit no Icarus com %d jatos. Tempos em ciclos.\n"
        "A coluna NPU é a mesma rede na NPU de um MAC (as entradas, uma por ciclo, mais a conta).\n\n"
        "## Em camadas\n\n%s\n\n## Em série\n\nA latência conta da primeira entrada ao fim, com as entradas uma por ciclo.\n\n%s\n"
        % (a.jatos, "\n".join(linhas), "\n".join(serie)))
    print("escrito", mostra(SAIDA))
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
