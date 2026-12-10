"""Área no Yosys do SAPHO que roda a tile_cnn, ao lado das NPUs, com o mesmo roteiro de síntese.

Uso, da raiz do projeto, depois de compara.py (que compila o SAPHO em build/sapho_vs_npu/cnn_sapho)
e de experiments/compressao_pesos/compressao.py --serial (as NPUs com e sem compressão):

    python3 experiments/sapho_vs_npu/mede_yosys.py

O SAPHO vai pelo caminho que o siena usa para um processador (siena/synthesis.py, parametros
"sapho"): synth_intel_alm, Cyclone V, com as memórias carregadas dos .mif. As NPUs saem dos
manifestos (siena.json) que compressao.py deixou medidos em build/compressao_pesos/serial/. A
latência do SAPHO é a do Quartus (ramo quartus-area, results/quartus.md), a mesma da simulação de
compara.py. Escreve results/yosys.md.

Uma diferença de ferramenta pesa na leitura: a pilha de dados do SAPHO (64 x 32 bits) o Quartus
montou em 2054 registradores, e o Yosys em MLAB. Os registradores do SAPHO só se comparam no Quartus.
"""
import json
import pathlib
import sys

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(AQUI))
from siena import synthesis  # noqa: E402
from compara import IMPRESSAO, TRABALHO, impressao  # noqa: E402

NPUS = RAIZ / "build" / "compressao_pesos" / "serial"
LATENCIA_SAPHO = 432695     # ciclos entre saídas, Quartus e simulação


def main():
    proc = TRABALHO / "cnn_sapho" / "cnn_sapho"
    for arq, esperado in IMPRESSAO.items():
        assert impressao(proc / arq) == esperado, "%s não é o processador de compara.py: rode compara.py" % arq
    sapho = synthesis.resume(synthesis.sintetiza(TRABALHO, [], "cnn_sapho", "sapho"))
    assert not str(sapho[0]).startswith("error"), sapho[0]

    linhas = []
    for nome, rotulo in (("tile_cnn_plana", "NPU, 1 MAC, memória exata"),
                         ("tile_cnn_rice", "NPU, 1 MAC, pesos comprimidos (serial)")):
        m = json.load(open(NPUS / nome / "siena.json", encoding="utf-8"))
        medida, teste = m["measure"], m["test"]
        assert "error" not in medida and teste["status"] == "PASS", nome
        linhas.append((rotulo, [medida[c] for c in synthesis.CAMPOS], teste["latency"]))
    linhas.append(("SAPHO com a CNN em C±", sapho, LATENCIA_SAPHO))

    texto = ["Saída de `mede_yosys.py`: Yosys `synth_intel_alm`, Cyclone V, o mesmo roteiro de `siena measure`.",
             "Latência em ciclos entre uma saída e a seguinte.", "",
             "| circuito | LUTs | registradores | multiplicadores | M10K | MLAB | latência (ciclos) |",
             "|---|---|---|---|---|---|---|"]
    texto += ["| %s | %s | %s | %s | %s | %s | %d |" % ((r,) + tuple(v) + (lat,)) for r, v, lat in linhas]
    texto += ["", "A pilha de dados do SAPHO (64 x 32 bits) fica em MLAB no Yosys e em 2054 registradores no "
              "Quartus (ramo quartus-area): os registradores do SAPHO só se comparam no Quartus."]
    (AQUI / "results" / "yosys.md").write_text("\n".join(texto) + "\n", encoding="utf-8")
    print("\n".join(texto))


if __name__ == "__main__":
    main()
