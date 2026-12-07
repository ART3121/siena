"""Gera uma NPU para cada conjunto de redes e confere cada uma na simulação.

Uso, da raiz do projeto:

    python3 experiments/demo_npu.py [--jatos N]

Para cada conjunto abaixo: compila_npu dimensiona a NPU e escreve o topo dela,
o roteiro e o testbench em build/, `aurora sim` roda o testbench, e o resultado
(parâmetros gerados, blocos presentes, ciclos por jato, erros) vai para
results/npu_conjuntos.md. Os módulos são os mesmos em todos; o topo de cada NPU
só tem os blocos que as redes dela usam. Depois dos conjuntos
com um MAC vêm alguns com mais MACs e com o bloco que pula os pesos nulos.
"""
import argparse
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from compila_npu import compila

from caminhos import RAIZ, HARDWARE, PROJETO, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, prepara_build, pasta_gerada  # noqa: E402,F401
SAIDA = MEDIDAS / "npu_conjuntos.md"

CONJUNTOS = [
    ("só a linear", ["jet_linear"]),
    ("só a pequena", ["jet_mlp_b"]),
    ("só o jet tagger", ["jet_tagger"]),
    ("só a de normalização em lote", ["jet_norm_lote"]),
    ("só a larga", ["jet_larga"]),
    ("só a conv1D", ["jet_conv"]),
    ("linear e pequena", ["jet_linear", "jet_mlp_b"]),
    ("jet tagger, inteiro e podado", ["jet_tagger", "jet_podada"]),
    ("jet tagger e pequena", ["jet_tagger", "jet_mlp_b"]),
    ("conv1D e jet tagger", ["jet_conv", "jet_tagger"]),
    ("as seis densas", ["jet_linear", "jet_mlp_b", "jet_tagger", "jet_podada", "jet_norm_lote", "jet_larga"]),
    ("as sete", ["jet_linear", "jet_mlp_b", "jet_tagger", "jet_podada", "jet_norm_lote", "jet_larga",
                 "jet_conv"]),
]

# os mesmos conjuntos com o que se pede à NPU: (nome, redes, MACs, pula pesos nulos)
PEDIDOS = [(nome, redes, 1, False) for nome, redes in CONJUNTOS] + [
    ("jet tagger e pequena", ["jet_tagger", "jet_mlp_b"], 2, False),
    ("jet tagger e pequena", ["jet_tagger", "jet_mlp_b"], 4, False),
    ("jet tagger e pequena", ["jet_tagger", "jet_mlp_b"], 8, False),
    ("jet tagger e pequena", ["jet_tagger", "jet_mlp_b"], 16, False),
    ("conv1D e jet tagger", ["jet_conv", "jet_tagger"], 8, False),
    ("as sete", CONJUNTOS[-1][1], 8, False),
    ("jet tagger, inteiro e podado", ["jet_tagger", "jet_podada"], 1, True),
    ("só o jet tagger podado", ["jet_podada"], 1, False),
    ("só o jet tagger podado", ["jet_podada"], 1, True),
    ("as seis densas", CONJUNTOS[-2][1], 1, True),
]


def simula(destino):
    tb = rel(destino / "npu_tb.v")
    r = subprocess.run(["aurora", "sim", tb, "--timeout", "900"],
                       cwd=PROJETO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    # a AURORA põe no projeto todo testbench que simula: este sai de novo
    subprocess.run(["aurora", "remove", tb], cwd=PROJETO, capture_output=True, text=True)
    texto = r.stdout + r.stderr
    redes = [tuple(int(v) for v in m) for m in re.findall(
        r"network \d+: (\d+) words loaded, (\d+) samples, (\d+) cycles per sample, (\d+) errors", texto)]
    return "npu_tb: PASSED" in texto, redes, texto


def main():
    args = argparse.ArgumentParser(description="uma NPU por conjunto de redes")
    args.add_argument("--jatos", type=int, default=20, help="jatos de teste por rede")
    a = args.parse_args()

    geradas = ["| conjunto | MACs | pula nulos | XB | WB | AB | AMAX | WMAX | BMAX | LMAX | comando | ReLU | conv1D | deslocador |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    rodadas = ["| conjunto | MACs | pula nulos | rede | forma | palavras carregadas | produtos | ciclos por jato | jatos | erros |",
               "|---|---|---|---|---|---|---|---|---|---|"]
    falhou = False
    for nome, redes, mult, esparsa in PEDIDOS:
        npu, resumo, destino = compila([REDES / r for r in redes], a.jatos, mult, esparsa)
        pedido = "%d | %s" % (mult, "sim" if esparsa else "não")
        passou, medidas, texto = simula(destino)
        if not passou or len(medidas) != len(redes):
            falhou = True
            print("FALHOU: %s\n%s" % (nome, texto[-2000:]))
        geradas.append("| %s | %s | %d | %d | %d | %d | %d | %d | %d | %d bits | %s | %s | %s |" % (
            nome, pedido, npu["XB"], npu["WB"], npu["AB"], npu["AMAX"], npu["WMAX"], npu["BMAX"],
            npu["LMAX"], npu["bits_comando"], "gerada" if npu["HAS_RELU"] else "não gerada",
            "gerada" if npu["HAS_CONV"] else "não gerada",
            "variável" if npu["FIXED_SHIFT"] < 0 else "fixo em %d" % npu["FIXED_SHIFT"]))
        for r, m in zip(resumo, medidas):
            rodadas.append("| %s | %s | %s | %s | %d | %d | %d | %d | %d |" % (
                nome, pedido, r["nome"], r["forma"], m[0], r["produtos"], m[2], m[1], m[3]))
        print("%-30s %2d MACs%s  %s" % (nome, mult, ", pula nulos" if esparsa else "", "passou" if passou else "FALHOU"),
              flush=True)

    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(encoding="utf-8", data=
        "# Uma NPU por conjunto de redes\n\n"
        "Escrito por experiments/demo_npu.py. Os módulos são os mesmos em todas as linhas; o topo de cada\n"
        "NPU e os parâmetros são os que tools/compila_npu.py escreveu para o conjunto. Simulação no Icarus, saídas\n"
        "conferidas bit a bit contra o modelo de referência, %d jatos por rede.\n\n"
        "## O que foi gerado\n\n%s\n\n## O que rodou\n\n%s\n"
        % (a.jatos, "\n".join(geradas), "\n".join(rodadas)))
    print("escrito", mostra(SAIDA))
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
