"""Bits de fração dos pesos e das ativações em separado, e depois camada por camada.

Uso, da raiz do projeto:

    uv run --no-project --python 3.12 --with pyarrow --with numpy \\
        python experiments/analisa_bits.py

Parte da rede com a normalização dobrada na primeira camada (analisa_dados.py).

A. Grade: FW bits de fração em todos os pesos, FA em todas as ativações.
B. Busca camada por camada: a partir de 12 bits em tudo, sai um bit por vez
   de onde o custo mais cai, enquanto a acurácia ficar dentro da tolerância.
   A saída da última camada não entra no custo, então fica onde começou.
C. A configuração achada conferida contra siena/reference.py, bit a bit.

A aritmética de uma camada, com FE bits de fração na entrada, FW nos pesos e
FS na saída: o acumulador tem FE + FW bits de fração, o viés está nessa
escala, e o deslocamento é FE + FW - FS.
"""
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401
from analisa_dados import bits_inteiros, carrega, janelas, passa_float, satura  # noqa: E402
from siena.reference import densa  # noqa: E402

BUSCA = 20_000        # jatos usados na busca
VALIDA = 100_000      # jatos usados para conferir o resultado (outros, se houver)
CONFERE = 200         # jatos passados também por densa.py
TOPO = 12             # bits de fração de partida
ORDEM = np.array(list("gqwzt"))   # a ordem das saídas, achada em analisa_dados.py
TOLERANCIAS = [0.002, 0.005, 0.01]


def dobra(rede, media, desvio):
    """a mesma rede para entradas com média 0 e desvio 1"""
    nova = {"camadas": [dict(c) for c in rede["camadas"]]}
    c1 = nova["camadas"][0]
    c1["W"] = rede["camadas"][0]["W"] * desvio
    c1["b"] = rede["camadas"][0]["b"] + rede["camadas"][0]["W"] @ media
    return nova


def quantiza(rede, X, fa, fw, ia):
    """entradas, pesos e vieses em inteiros; fa[0] é a entrada, fa[l+1] a saída da camada l"""
    x = satura(np.rint(X * (1 << fa[0])).astype(np.int64), ia[0] + fa[0])
    W = [np.rint(c["W"] * (1 << fw[l])).astype(np.int64) for l, c in enumerate(rede["camadas"])]
    b = [np.rint(c["b"] * (1 << (fa[l] + fw[l]))).astype(np.int64)
         for l, c in enumerate(rede["camadas"])]
    return x, W, b


def passa_fixo(rede, X, fa, fw, ia):
    a, W, b = quantiza(rede, X, fa, fw, ia)
    for l, c in enumerate(rede["camadas"]):
        # o produto em float64 é exato enquanto a soma couber em 53 bits
        soma = janelas(a, c).astype(np.float64) @ W[l].T.astype(np.float64)
        assert np.abs(soma).max() < 2.0 ** 52
        acc = (soma.astype(np.int64) + b[l]).reshape(len(a), -1)
        desloca = fa[l] + fw[l] - fa[l + 1]
        acc = acc >> desloca if desloca >= 0 else acc << -desloca
        if c["ativacao"] == "relu":
            acc = np.maximum(acc, 0)
        a = satura(acc, ia[l + 1] + fa[l + 1])
    return a


def main():
    X, classe, rede = carrega()
    media, desvio = X.mean(0), X.std(0)
    rede = dobra(rede, media, desvio)
    n = len(rede["camadas"])
    nomes = [c["nome"] for c in rede["camadas"]]

    rng = np.random.default_rng(2026)
    idx = rng.permutation(len(X))
    ib, iv = idx[:BUSCA], idx[BUSCA:BUSCA + VALIDA]
    Xb, cb = (X[ib] - media) / desvio, classe[ib]
    Xv, cv = (X[iv] - media) / desvio, classe[iv]

    # bits inteiros, pela faixa em float nos jatos de validação
    saidas = passa_float(rede, Xv)
    ia = [bits_inteiros(np.abs(Xv).max())] + [bits_inteiros(np.abs(s).max()) for s in saidas]
    iw = [bits_inteiros(np.abs(c["W"]).max()) for c in rede["camadas"]]
    float_b = (ORDEM[passa_float(rede, Xb)[-1].argmax(1)] == cb).mean()
    float_v = (ORDEM[saidas[-1].argmax(1)] == cv).mean()
    escolha_float_v = saidas[-1].argmax(1)

    def acuracia(fa, fw, Xq=Xb, cq=cb):
        return (ORDEM[passa_fixo(rede, Xq, fa, fw, ia).argmax(1)] == cq).mean()

    def custo(fa, fw):
        """soma, sobre as multiplicações, de bits da entrada x bits do peso"""
        return sum(c["W"].size * (ia[l] + fa[l]) * (iw[l] + fw[l])
                   for l, c in enumerate(rede["camadas"]))

    print("Acurácia em float: %.4f na busca (%d jatos), %.4f na validação (%d jatos)"
          % (float_b, BUSCA, float_v, len(iv)))
    print("Bits inteiros com sinal: ativações %s, pesos %s" % (ia, iw))

    # A. grade
    valores = [2, 4, 6, 8, 10, 12]
    print("\nA. Acurácia na busca: FW em todos os pesos (linhas), FA em todas as ativações (colunas)")
    print("   FW\\FA " + "".join("%8d" % v for v in valores))
    for FW in valores:
        linha = [acuracia([FA] * (n + 1), [FW] * n) for FA in valores]
        print("   %5d " % FW + "".join("%8.4f" % v for v in linha))

    # B. busca camada por camada
    print("\nB. Menor largura por camada; larguras totais = bits inteiros + fração")
    for tol in TOLERANCIAS:
        fa, fw = [TOPO] * (n + 1), [TOPO] * n
        alvo = float_b - tol
        # a cada passo, tira um bit de onde o custo mais cai sem passar da tolerância
        while True:
            melhor = None
            for lista, l in [(fw, l) for l in range(n)] + [(fa, l) for l in range(n + 1)]:
                if lista[l] == 0:
                    continue
                lista[l] -= 1
                if acuracia(fa, fw) >= alvo:
                    c = custo(fa, fw)
                    if melhor is None or c < melhor[0]:
                        melhor = (c, lista, l)
                lista[l] += 1
            if melhor is None:
                break
            melhor[1][melhor[2]] -= 1
        y = passa_fixo(rede, Xv, fa, fw, ia)
        ac = (ORDEM[y.argmax(1)] == cv).mean()
        igual = (y.argmax(1) == escolha_float_v).mean()
        print("\n   tolerância de %.1f ponto: acurácia %.4f na validação (float %.4f), %.2f%% igual ao float"
              % (100 * tol, ac, float_v, 100 * igual))
        print("   %-16s %10s %10s %10s %12s" % ("camada", "entrada", "peso", "saída", "acumulador"))
        for l, c in enumerate(rede["camadas"]):
            e, w, s = ia[l] + fa[l], iw[l] + fw[l], ia[l + 1] + fa[l + 1]
            acc = e + w + int(np.ceil(np.log2(c["W"].shape[1]))) + 1
            print("   %-16s %10d %10d %10d %12d%s"
                  % (nomes[l], e, w, s, acc, "" if max(e, w) <= 18 else "   (passa de 18x18)"))
        print("   fração: ativações %s, pesos %s; soma de entrada x peso sobre as multiplicações: %d"
              % (fa, fw, custo(fa, fw)))
        final = (list(fa), list(fw))

    # C. a última configuração contra densa.py
    fa, fw = final
    y = passa_fixo(rede, Xv[:CONFERE], fa, fw, ia)
    xq, Wq, bq = quantiza(rede, Xv[:CONFERE], fa, fw, ia)
    diferentes = 0
    for k in range(CONFERE):
        a = [int(v) for v in xq[k]]
        for l, c in enumerate(rede["camadas"]):
            a = densa(a, [[int(v) for v in linha] for linha in Wq[l]], [int(v) for v in bq[l]],
                      fa[l] + fw[l] - fa[l + 1], c["ativacao"] == "relu", 56, ia[l + 1] + fa[l + 1])
        diferentes += a != [int(v) for v in y[k]]
    print("\nC. numpy contra siena/reference.py na última configuração: %d de %d jatos diferentes"
          % (diferentes, CONFERE))


if __name__ == "__main__":
    main()
