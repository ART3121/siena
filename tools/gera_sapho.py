"""A rede em C±, para rodar em um processador SAPHO: o ponto de partida da comparação.

Uso, da raiz do projeto:

    python3 tools/gera_sapho.py PASTA [--forma laco|dirac] [--bits B] [--jatos N]

PASTA tem um rede_fixa.json (de quantiza_rede.py), só com camadas densas. O
programa faz a mesma conta do modelo de referência (tools/densa.py) com o
int do SAPHO: soma dos produtos, viés, deslocamento aritmético (>>>), ReLU
(pset) e saturação. Há duas formas de escrever a soma dos produtos:

  laco   dois laços for por camada, um peso por volta. O programa não cresce
         com a rede; cada produto custa as instruções de uma volta do laço.
  dirac  a notação de Dirac do C±, a # |W|x⟩, uma linha por camada. O YANC
         9.1 desenrola a conta: três instruções por produto, e o programa
         cresce com o número de pesos.

O processador se chama NOME_FORMA (NOME é o da pasta da rede), com _bB no
fim se a palavra não for de 32 bits, e fica na raiz do projeto, onde a
AURORA põe os processadores:

  NOME_FORMA/NOME_FORMA.cmm   o programa
  NOME_FORMA/wL.txt, bL.txt   os pesos e os vieses da camada L, um por linha
  NOME_FORMA/input_0.txt      as entradas dos jatos de teste, para o
                              testbench do próprio YANC (aurora sim -p)
  build/sapho_NOME_FORMA/    sapho_tb.v, x.hex e y.hex: o testbench que
                              confere as saídas e conta os ciclos

Depois dos jatos de teste o testbench passa vetores de canto: todas as
entradas no maior valor, todas no menor, e as entradas com o sinal dos pesos
dos dois primeiros neurônios. Servem para a saturação, que é um desvio no
programa e que os jatos de teste podem nunca tomar.

e confere com:  aurora sim build/sapho_NOME_FORMA/sapho_tb.v

O int do SAPHO tem até 32 bits e a soma dá a volta em silêncio, como em
qualquer complemento de dois. Por isso o gerador calcula, para cada neurônio,
o maior valor que a soma com o viés pode ter (soma dos módulos dos pesos
vezes a maior entrada, mais o módulo do viés) e para se ele não couber na
palavra: cabendo o resultado final, as voltas no meio da soma não mudam nada.
--bits escolhe a palavra (#NUBITS); sem ele, 32.

A sintaxe é a do YANC 9.1, o do bundle da AURORA 1.1.0: vetor inicializado
só por arquivo, sem += e sem lista entre chaves.
"""
import argparse
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from densa import camada as passa_camada  # noqa: E402

from caminhos import RAIZ, HARDWARE, PROJETO, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, prepara_build, pasta_gerada  # noqa: E402,F401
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
    f = ["// Escrito por tools/gera_sapho.py: não editar.",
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


def gera(pasta, forma="laco", bits=32, jatos=None):
    """escreve o processador e o testbench; devolve o que foi escrito e o que os vetores exercitam"""
    pasta = pathlib.Path(pasta)
    rede = json.load(open(pasta / "rede_fixa.json"))
    camadas = rede["camadas"]
    if any("posicoes" in c for c in camadas):
        sys.exit("gera_sapho.py: %s tem conv1D, e este gerador só faz camadas densas" % pasta.name)
    precisa = bits_necessarios(camadas)
    if precisa > bits:
        sys.exit("gera_sapho.py: as somas de %s pedem %d bits e a palavra tem %d" % (pasta.name, precisa, bits))
    if not 2 <= bits <= 32:
        sys.exit("gera_sapho.py: o SAPHO tem palavra de 2 a 32 bits")

    nome = "%s_%s%s" % (pasta.name, forma, "" if bits == 32 else "_b%d" % bits)
    prepara_build()
    proc = PROJETO / nome
    if not (proc / (nome + ".cmm")).exists():
        r = subprocess.run(["aurora", "proc", "add", nome], cwd=PROJETO, capture_output=True, text=True)
        if r.returncode:
            sys.exit("gera_sapho.py: a AURORA não criou o processador %s\n%s" % (nome, r.stdout + r.stderr))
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

    destino = pasta_gerada("sapho_" + nome)
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "x.hex").write_text(hexa(x, bits))
    (destino / "y.hex").write_text(hexa(y, bits))
    produtos = sum(c["entradas"] * c["saidas"] for c in camadas)
    troca = {"NAME": nome, "NET": pasta.name, "DIR": rel(destino),
             "NV": len(vetores) + len(extremos), "NT": len(vetores),
             "NI": camadas[0]["entradas"], "NO": camadas[-1]["saidas"], "NB": bits,
             # folga larga: o laço, a forma mais lenta, gasta 16 ciclos por produto
             "LIMIT": (len(vetores) + len(extremos)) * (40 * produtos + 10000)}
    tb = (MODELOS / "sapho_tb.v.template").read_text()
    for k, v in troca.items():
        tb = tb.replace("@%s@" % k, str(v))
    (destino / "sapho_tb.v").write_text(tb)
    return {"nome": nome, "destino": destino, "bits": precisa, "produtos": produtos,
            "jatos": len(vetores), "cantos": len(extremos), "saturou": saturou}


def main():
    args = argparse.ArgumentParser(description="a rede em C±, para um processador SAPHO")
    args.add_argument("pasta", nargs="?", default=str(REDES / "jet_tagger"))
    args.add_argument("--forma", choices=FORMAS, default="laco")
    args.add_argument("--bits", type=int, default=32, help="a palavra do processador (#NUBITS)")
    args.add_argument("--jatos", type=int, help="jatos de teste (sem isto, todos)")
    a = args.parse_args()
    g = gera(a.pasta, a.forma, a.bits, a.jatos)
    print("processador %s, palavra de %d bits (as somas pedem %d)" % (g["nome"], a.bits, g["bits"]))
    print("%d jatos de teste, com %d ativações saturadas; %d vetores de canto, com %d"
          % (g["jatos"], g["saturou"][0], g["cantos"], g["saturou"][1]))
    print("confere com, em build/:  aurora sim %s/sapho_tb.v" % rel(g["destino"]))


if __name__ == "__main__":
    main()
