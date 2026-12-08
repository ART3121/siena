"""A mesma rede em ponto fixo pelo alkaid (antigo da4ml), para comparar com o circuito dedicado.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with alkaid python experiments/compara_alkaid.py [PASTA [CORTE]]

Sem PASTA, networks/jet_tagger. O alkaid gera Verilog puro, sem HLS, mas só o
circuito todo em paralelo (um resultado por ciclo): os produtos por
constantes viram um grafo de somadores, sem multiplicador.

A rede descrita ao alkaid é a de PASTA/rede_fixa.json, com os mesmos pesos
inteiros e a mesma aritmética de siena/reference.py: a saída de cada camada é
quantizada com corte dos bits de baixo (TRN) e saturação (SAT), nas larguras
da camada. O que o script faz:

1. passa os jatos de teste pelo interpretador inteiro do alkaid e compara
   com o modelo de referência, saída por saída;
2. escreve o Verilog em build/alkaid_NOME/, em pipeline com um registro a
   cada CORTE somadores em série (sem CORTE, 5; o atraso é a estimativa do
   alkaid, um por somador);
3. se achar o Verilator (o do bundle da AURORA), compila o Verilog e compara
   de novo.

Imprime o que o alkaid estima do circuito: somadores, profundidade, estágios.
"""
import json
import os
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.reference import camada as passa_camada  # noqa: E402

from alkaid.codegen import RTLModel  # noqa: E402
from alkaid.trace import FVArrayInput, trace  # noqa: E402
from alkaid.trace.ops import quantize, relu  # noqa: E402

from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
from siena import tools  # noqa: E402


def main():
    pasta = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else REDES / "jet_tagger"
    corte = float(sys.argv[2]) if len(sys.argv) > 2 else 5
    rede = json.load(open(pasta / "rede_fixa.json"))
    camadas = rede["camadas"]
    assert all(c.get("posicoes", 1) == 1 for c in camadas), "só camadas densas"

    # bits de fração de cada sinal: a entrada tem os das ativações, e cada camada
    # soma os dos pesos e tira o deslocamento
    fa = [rede["fracao_ativacoes"]]
    for c in camadas:
        fa.append(fa[-1] + rede["fracao_pesos"] - c["desloca"])

    def opera(x):
        # k = 1 bit de sinal, i bits inteiros sem o sinal, f de fração
        # a entrada só aceita WRAP; os jatos de teste já cabem na largura
        a = quantize(x, 1, camadas[0]["bits_entrada"] - fa[0] - 1, fa[0], "WRAP", "TRN")
        for l, c in enumerate(camadas):
            W = np.array(c["pesos"], dtype=np.float64) / 2.0 ** rede["fracao_pesos"]
            b = np.array(c["vies"], dtype=np.float64) / 2.0 ** (fa[l] + rede["fracao_pesos"])
            a = W @ a + b
            a = quantize(a, 1, c["bits_saida"] - fa[l + 1] - 1, fa[l + 1], "SAT", "TRN")
            if c["relu"]:
                a = relu(a)
        return a

    entrada = FVArrayInput((camadas[0]["entradas"],))
    comb = trace(entrada, opera(entrada))

    jatos = np.array(rede["jatos"], dtype=np.float64)
    esperado = []
    for jato in rede["jatos"]:
        a = jato
        for c in camadas:
            a = passa_camada(a, c)
        esperado.append(a)
    esperado = np.array(esperado)

    def compara(nome, y):
        y = np.rint(np.asarray(y, dtype=np.float64).reshape(esperado.shape) * 2.0 ** fa[-1]).astype(np.int64)
        dif = int((y != esperado).sum())
        print("  %s: %d de %d saídas diferentes do modelo de referência, em %d jatos"
              % (nome, dif, esperado.size, len(esperado)))
        return dif

    print("rede %s, %s" % (pasta.name, " -> ".join([str(camadas[0]["entradas"])] + [str(c["saidas"]) for c in camadas])))
    compara("interpretador do alkaid", comb.predict(jatos / 2.0 ** fa[0]))
    print("  combinacional: %d operações, custo %.0f (o alkaid soma os bits de cada somador)"
          % (len(comb.ops), comb.cost))

    destino = pasta_gerada("alkaid_%s" % pasta.name)
    modelo = RTLModel(comb, destino, flavor="verilog", latency_cutoff=corte)
    modelo.write()
    print("  Verilog em %s, com registro a cada %g somadores em série" % (mostra(destino), corte))
    meta = json.load(open(destino / "metadata.json"))
    fecha_projeto(destino, [rel(f) for f in sorted(destino.glob("src/**/*.v")) if "wrapper" not in f.name],
                  meta["top_module"])
    print("  em pipeline: latência de %d ciclos, um resultado por ciclo; custo %.0f, %d bits de registro"
          % (meta["latency"], meta["cost"], meta["reg_bits"]))
    verilator = tools.find("verilator", required=False)
    if verilator:
        os.environ["PATH"] = "%s%s%s" % (verilator.parent, os.pathsep, os.environ["PATH"])
        modelo.compile()
        compara("Verilog do alkaid no Verilator", modelo.predict(jatos / 2.0 ** fa[0]))
    else:
        print("  Verilator não achado: o Verilog não foi simulado")


if __name__ == "__main__":
    main()
