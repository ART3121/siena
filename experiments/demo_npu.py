"""Gera uma NPU para cada conjunto de redes e confere cada uma na simulação.

Uso, da raiz do projeto:

    python3 experiments/demo_npu.py [--jatos N]

Para cada conjunto abaixo: compila_npu dimensiona a NPU e escreve o roteiro,
`aurora sim tb/npu_tb.v` roda o Verilog, e o resultado (parâmetros gerados,
blocos presentes, ciclos por jato, erros) vai para results/npu_conjuntos.md.
O rtl/core/npu.v é o mesmo em todos; só mudam os parâmetros. Depois dos conjuntos
com um MAC vêm alguns com mais MACs e com o bloco que pula os pesos nulos.
"""
import argparse
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from compila_npu import compila

from caminhos import RAIZ, PROJETO, RTL, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, NUCLEO_NPU, NUCLEO_DENSA, ADAPTADOR_LINK, rel, mostra  # noqa: E402,F401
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


def simula():
    r = subprocess.run(["aurora", "sim", "tb/npu_tb.v", "--timeout", "900"],
                       cwd=PROJETO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    texto = r.stdout + r.stderr
    redes = [tuple(int(v) for v in m) for m in re.findall(
        r"rede \d+: (\d+) palavras carregadas, (\d+) jatos, (\d+) ciclos por jato, (\d+) erros", texto)]
    return "npu_tb: PASSOU" in texto, redes, texto


def main():
    args = argparse.ArgumentParser(description="uma NPU por conjunto de redes")
    args.add_argument("--jatos", type=int, default=20, help="jatos de teste por rede")
    a = args.parse_args()

    geradas = ["| conjunto | MACs | pula nulos | XB | WB | AB | AMAX | PMAX | VMAX | LMAX | comando | ReLU | conv1D | deslocador |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    rodadas = ["| conjunto | MACs | pula nulos | rede | forma | palavras carregadas | produtos | ciclos por jato | jatos | erros |",
               "|---|---|---|---|---|---|---|---|---|---|"]
    falhou = False
    for nome, redes, mult, esparsa in PEDIDOS:
        npu, resumo = compila([REDES / r for r in redes], a.jatos, mult, esparsa)
        pedido = "%d | %s" % (mult, "sim" if esparsa else "não")
        passou, medidas, texto = simula()
        if not passou or len(medidas) != len(redes):
            falhou = True
            print("FALHOU: %s\n%s" % (nome, texto[-2000:]))
        geradas.append("| %s | %s | %d | %d | %d | %d | %d | %d | %d | %d bits | %s | %s | %s |" % (
            nome, pedido, npu["XB"], npu["WB"], npu["AB"], npu["AMAX"], npu["PMAX"], npu["VMAX"],
            npu["LMAX"], npu["bits_comando"], "gerada" if npu["TEM_RELU"] else "não gerada",
            "gerada" if npu["TEM_CONV"] else "não gerada",
            "variável" if npu["DESLOCA_FIXO"] < 0 else "fixo em %d" % npu["DESLOCA_FIXO"]))
        for r, m in zip(resumo, medidas):
            rodadas.append("| %s | %s | %s | %s | %d | %d | %d | %d | %d |" % (
                nome, pedido, r["nome"], r["forma"], m[0], r["produtos"], m[2], m[1], m[3]))
        print("%-30s %2d MACs%s  %s" % (nome, mult, ", pula nulos" if esparsa else "", "passou" if passou else "FALHOU"),
              flush=True)

    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(encoding="utf-8", data=
        "# Uma NPU por conjunto de redes\n\n"
        "Escrito por experiments/demo_npu.py. O rtl/core/npu.v é o mesmo em todas as linhas; os parâmetros\n"
        "são os que tools/compila_npu.py escolheu para o conjunto. Simulação no Icarus, saídas\n"
        "conferidas bit a bit contra o modelo de referência, %d jatos por rede.\n\n"
        "## O que foi gerado\n\n%s\n\n## O que rodou\n\n%s\n"
        % (a.jatos, "\n".join(geradas), "\n".join(rodadas)))
    print("escrito", mostra(SAIDA))
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
