"""The network in C±, to run on a SAPHO processor: the baseline of the comparison.

Research only, not a siena mode: demo_sapho.py uses it to measure what the
network costs in software on SAPHO, against the circuits siena makes. forma
is the form of the sum of products and bits the processor word (#NUBITS),
and sapho_tb.v.template, in this folder, the testbench. The network must
have dense layers only. The program makes the same computation as the
reference model (siena/reference.py) with the SAPHO int: sum of products,
bias, arithmetic shift (>>>), ReLU (pset) and saturation. The two forms
(the C± program keeps its Portuguese names, as the SAPHO code does):

  laco   ("loop") two for loops per layer, one weight per turn. The program
         does not grow with the network; each product costs the
         instructions of one turn of the loop.
  dirac  the C± Dirac notation, a # |W|x⟩, one line per layer. YANC 9.1
         unrolls the computation: three instructions per product, and the
         program grows with the number of weights.

The processor is named NAME_FORM (NAME is the network folder's), with _bB at
the end when the word is not 32 bits. The output folder, with its
siena.json, holds:

  NAME_FORM/NAME_FORM.cmm     the processor: the program
  NAME_FORM/wL.txt, bL.txt    the weights and biases of layer L, one per line
  NAME_FORM/input_0.txt       the inputs of the test samples, for YANC's own
                              testbench
  sapho_tb.v, x.hex, y.hex    the testbench that checks the outputs and
                              counts the cycles

After the test samples the testbench feeds corner vectors: every input at the
largest value, every input at the smallest, and inputs with the sign of the
weights of the first two neurons. They exercise saturation, which is a
branch in the program that the test samples may never take.

The SAPHO int has up to 32 bits and a sum wraps around silently, as in any
two's complement. So the generator computes, for each neuron, the largest
value the sum with the bias can reach (the sum of the absolute weights times
the largest input, plus the absolute bias) and stops if it does not fit the
word: when the final result fits, the wraps in the middle of the sum change
nothing.

The syntax is that of YANC 9.1 (the one in the AURORA 1.1.0 bundle): arrays
initialized only from a file, no += and no list between braces.
"""
import json
import pathlib

import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.reference import camada as passa_camada  # noqa: E402
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, pasta_saida, fecha_projeto, registra_processador, SienaError, arquivos_do_projeto  # noqa: E402,F401
FORMAS = ("laco", "dirac")


def pior_soma(c):
    """o maior módulo que a soma de um neurônio da camada pode ter, com o viés"""
    xmax = 1 << (c["bits_entrada"] - 1)
    return max(sum(abs(w) for w in linha) * xmax + abs(b) for linha, b in zip(c["pesos"], c["vies"]))


def bits_necessarios(camadas):
    """a menor palavra em que cabem as somas, os pesos e os vieses de todas as camadas"""
    maior = max(max(pior_soma(c) for c in camadas),
                max(abs(w) for c in camadas for linha in c["pesos"] for w in linha))
    return maior.bit_length() + 1


def ativacao(c, origem, recuo):
    """as linhas que levam `origem` à ativação da camada, em acc: desloca, ReLU e satura"""
    lim = (1 << (c["bits_saida"] - 1)) - 1
    v = "%s >>> %d" % (origem, c["desloca"]) if c["desloca"] else origem
    if c["relu"]:
        linhas = ["acc = pset(%s);" % v, "if (acc > %d) acc = %d;" % (lim, lim)]
    else:
        linhas = ["acc = %s;" % v, "if (acc > %d) acc = %d;" % (lim, lim),
                  "if (acc < -%d) acc = -%d;" % (lim + 1, lim + 1)]
    return [recuo + x for x in linhas]


def fonte(rede, nome, forma, bits):
    """o programa em C±"""
    camadas = rede["camadas"]
    ultima = len(camadas)
    f = ["// Escrito por siena/sapho.py: não editar.",
         "// A rede %s, de %s, em C±, na forma %s." % (nome, rede.get("origem", "rede_fixa.json"), forma),
         "// Lê as %d entradas de um jato na porta 0 e escreve as %d saídas na porta 0."
         % (camadas[0]["entradas"], camadas[-1]["saidas"]),
         "#NUBITS %d" % bits, "#NUIOIN 1", "#NUIOOU 1", ""]
    for n, c in enumerate(camadas, 1):
        if forma == "dirac":
            f.append('int W%d[%d][%d] "w%d.txt";' % (n, c["saidas"], c["entradas"], n))
        else:
            f.append('int w%d[%d] "w%d.txt";' % (n, c["saidas"] * c["entradas"], n))
        f.append('int b%d[%d] "b%d.txt";' % (n, c["saidas"], n))
    f += ["", "int a0[%d];" % camadas[0]["entradas"]]
    for n, c in enumerate(camadas, 1):
        if n < ultima or forma == "dirac":
            f.append("int a%d[%d];" % (n, c["saidas"]))
    f += ["", "void main()", "{", "    int j, k, p, acc;" if forma == "laco" else "    int j, acc;",
          "    while (1)", "    {",
          "        for (j = 0; j < %d; j++) a0[j] = in(0);" % camadas[0]["entradas"]]
    for n, c in enumerate(camadas, 1):
        guarda = "out(0, acc);" if n == ultima else "a%d[j] = acc;" % n
        f += ["", "        // camada %d, %s: %d entradas, %d saídas" % (n, c["nome"], c["entradas"], c["saidas"])]
        if forma == "laco":
            f += ["        p = 0;",
                  "        for (j = 0; j < %d; j++)" % c["saidas"],
                  "        {",
                  "            acc = b%d[j];" % n,
                  "            for (k = 0; k < %d; k++)" % c["entradas"],
                  "            {",
                  "                acc = acc + w%d[p] * a%d[k];" % (n, n - 1),
                  "                p++;",
                  "            }"]
            f += ativacao(c, "acc", "            ")
        else:
            f += ["        a%d # |W%d|a%d⟩;" % (n, n, n - 1),
                  "        for (j = 0; j < %d; j++)" % c["saidas"],
                  "        {"]
            f += ativacao(c, "(a%d[j] + b%d[j])" % (n, n), "            ")
        f += ["            " + guarda, "        }"]
    f += ["    }", "}", ""]
    return "\n".join(f)


def cantos(camadas):
    """entradas nos extremos da faixa, para a saturação acontecer"""
    c = camadas[0]
    hi = (1 << (c["bits_entrada"] - 1)) - 1
    lo = -hi - 1
    return [[hi] * c["entradas"], [lo] * c["entradas"]] + [
        [hi if w >= 0 else lo for w in linha] for linha in c["pesos"][:2]]


def passa(camadas, x):
    """as saídas do modelo de referência e quantas ativações saturaram no caminho"""
    saturou = 0
    for c in camadas:
        livre = passa_camada(x, c, bits_saida=c["bits_acc"])
        x = passa_camada(x, c)
        saturou += sum(1 for a, b in zip(livre, x) if a != b)
    return x, saturou


def hexa(valores, bits):
    return "".join("%0*x\n" % ((bits + 3) // 4, v & ((1 << bits) - 1)) for v in valores)


def gera(pasta, forma="laco", bits=32, jatos=None, saida=None):
    """escreve o processador e o testbench; devolve o que foi escrito e o que os vetores exercitam"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json"))
    camadas = rede["camadas"]
    if any("posicoes" in c for c in camadas):
        raise SienaError("%s has conv1D layers: the SAPHO program takes dense layers only" % pasta.name)
    precisa = bits_necessarios(camadas)
    if precisa > bits:
        raise SienaError("the sums of %s need %d bits and the processor word has %d" % (pasta.name, precisa, bits))
    if not 2 <= bits <= 32:
        raise SienaError("the SAPHO word goes from 2 to 32 bits, not %d" % bits)

    nome = "%s_%s%s" % (pasta.name, forma, "" if bits == 32 else "_b%d" % bits)
    destino = pasta_saida(saida, "sapho_" + nome)
    proc = destino / nome
    registra_processador(destino, nome)
    (proc / (nome + ".cmm")).write_text(fonte(rede, pasta.name, forma, bits))
    for n, c in enumerate(camadas, 1):
        (proc / ("w%d.txt" % n)).write_text("".join("%d\n" % w for linha in c["pesos"] for w in linha))
        (proc / ("b%d.txt" % n)).write_text("".join("%d\n" % b for b in c["vies"]))

    vetores = rede["jatos"][:jatos] if jatos else rede["jatos"]
    extremos = cantos(camadas)
    x, y, saturou = [], [], [0, 0]
    for n, v in enumerate(vetores + extremos):
        saidas, s = passa(camadas, v)
        saturou[n >= len(vetores)] += s
        x += v
        y += saidas
    (proc / "input_0.txt").write_text("".join("%d\n" % v for v in x))

    (destino / "x.hex").write_text(hexa(x, bits))
    (destino / "y.hex").write_text(hexa(y, bits))
    produtos = sum(c["entradas"] * c["saidas"] for c in camadas)
    troca = {"NAME": nome, "NET": pasta.name,
             "NV": len(vetores) + len(extremos), "NT": len(vetores),
             "NI": camadas[0]["entradas"], "NO": camadas[-1]["saidas"], "NB": bits,
             # folga larga: o laço, a forma mais lenta, gasta 16 ciclos por produto
             "LIMIT": (len(vetores) + len(extremos)) * (40 * produtos + 10000)}
    tb = (pathlib.Path(__file__).with_name("sapho_tb.v.template")).read_text()
    for k, v in troca.items():
        tb = tb.replace("@%s@" % k, str(v))
    (destino / "sapho_tb.v").write_text(tb)
    fecha_projeto(destino, tb="sapho_tb.v")
    return {"nome": nome, "destino": destino, "bits": precisa, "produtos": produtos,
            "jatos": len(vetores), "cantos": len(extremos), "saturou": saturou}
