"""Escreve os vetores de teste em tb/vectors/, a partir do modelo de referência.

Uso, da raiz do projeto:  python3 tools/gera_vetores.py [CAMADA [APERTA [NM [NP]]]]

Para o MAC (tb/mac_tb.v), com entradas sorteadas (semente fixa):
  mac_w.hex, mac_x.hex   SOMAS * TERMOS termos, um por linha
  mac_acc.hex            o acumulador esperado ao fim de cada soma

Para a camada densa (tb/dense_tb.v), com a rede em ponto fixo de
networks/jet_tagger/rede_fixa.json (escrita por quantiza_rede.py). CAMADA é o
índice da camada, e sem ele vale a última. Os jatos de teste passam pelas
camadas anteriores no modelo, então a entrada da camada é a que ela vê na
rede. APERTA tira esse número de bits da saída da camada, só para o teste
exercitar a saturação, que com as larguras da rede quase não acontece. NM é
o número de MACs da camada e NP os produtos por ciclo de cada um (sem eles, 1):
  dense_weights.hex      a memória de pesos, no formato de hardware/modules/dataflow/handshake/dense.v
  dense_bias.hex         um viés por saída, na escala do acumulador
  dense_x.hex            VETORES * ENTRADAS entradas
  dense_y.hex            VETORES * SAIDAS saídas esperadas
  dense_param.vh         os parâmetros da camada, para o testbench

Cada linha dos .hex é um número em hexadecimal, complemento de dois, na
largura do sinal.
"""
import json
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.reference import densa, mac  # noqa: E402
from siena.dataflow_handshake import memorias  # noqa: E402
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
DESTINO = VETORES
REDE = REDES / "jet_tagger" / "rede_fixa.json"

# o teste do MAC; as larguras são os parâmetros de tb/mac_tb.v
TERMOS = 32
SOMAS = 100
XB, WB, AB = 16, 16, 40


def sorteia(rng, bits):
    return rng.randrange(-(1 << (bits - 1)), 1 << (bits - 1))


def grava(nome, valores, bits):
    digitos = (bits + 3) // 4
    mascara = (1 << bits) - 1
    linhas = [format(v & mascara, "0%dx" % digitos) for v in valores]
    (DESTINO / nome).write_text("\n".join(linhas) + "\n")


def vetores_mac():
    rng = random.Random(2026)
    ws, xs, accs = [], [], []
    for _ in range(SOMAS):
        w = [sorteia(rng, WB) for _ in range(TERMOS)]
        x = [sorteia(rng, XB) for _ in range(TERMOS)]
        ws += w
        xs += x
        accs.append(mac(w, x, AB))
    grava("mac_w.hex", ws, WB)
    grava("mac_x.hex", xs, XB)
    grava("mac_acc.hex", accs, AB)
    print("  MAC: %d somas de %d termos" % (SOMAS, TERMOS))


def passa(camada, x):
    return densa(x, camada["pesos"], camada["vies"], camada["desloca"], camada["relu"],
                 camada["bits_acc"], camada["bits_saida"])


def vetores_densa(indice, aperta, nm, npc):
    rede = json.load(open(REDE))
    camadas = rede["camadas"]
    c = dict(camadas[indice])
    c["bits_saida"] -= aperta
    entradas, saidas = [], []
    for jato in rede["jatos"]:
        x = jato
        for anterior in camadas[:indice % len(camadas)]:
            x = passa(anterior, x)
        entradas += x
        saidas += passa(c, x)
    pesos, vies = memorias(c, nm, npc)
    (DESTINO / "dense_weights.hex").write_text(pesos)
    (DESTINO / "dense_bias.hex").write_text(vies)
    grava("dense_x.hex", entradas, c["bits_entrada"])
    grava("dense_y.hex", saidas, c["bits_saida"])
    (DESTINO / "dense_param.vh").write_text(
        "// written by tools/gera_vetores.py: layer %s\n" % c["nome"]
        + "".join("localparam %-8s = %d;\n" % (nome, valor) for nome, valor in (
            ("NI", c["entradas"]), ("NO", c["saidas"]), ("NM", nm), ("NP", npc),
            ("XB", c["bits_entrada"]), ("WB", c["bits_peso"]),
            ("AB", c["bits_acc"]), ("YB", c["bits_saida"]),
            ("SHIFT", c["desloca"]), ("RELU", int(c["relu"])),
            ("NV", len(rede["jatos"])))))

    limite = (1 << (c["bits_saida"] - 1)) - 1
    saturadas = sum(1 for y in saidas if y in (limite, -limite - 1))
    print("  camada %s, %d -> %d, %d MACs: %d jatos, %d de %d saídas saturadas"
          % (c["nome"], c["entradas"], c["saidas"], nm, len(rede["jatos"]), saturadas, len(saidas)))
    print("    bits: entrada %d, peso %d, acumulador %d, saída %d; desloca %d; relu %s"
          % (c["bits_entrada"], c["bits_peso"], c["bits_acc"], c["bits_saida"],
             c["desloca"], "sim" if c["relu"] else "não"))


def main():
    DESTINO.mkdir(parents=True, exist_ok=True)
    print("vetores em %s" % DESTINO)
    vetores_mac()
    vetores_densa(int(sys.argv[1]) if len(sys.argv) > 1 else -1,
                  int(sys.argv[2]) if len(sys.argv) > 2 else 0,
                  int(sys.argv[3]) if len(sys.argv) > 3 else 1,
                  int(sys.argv[4]) if len(sys.argv) > 4 else 1)


if __name__ == "__main__":
    main()
