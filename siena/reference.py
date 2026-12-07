"""Modelo de referência em ponto fixo.

Só inteiros do Python, sem ponto flutuante: o que estas funções devolvem é a
resposta certa, e o Verilog tem que dar os mesmos bits. A aritmética está
descrita no README, seção "Aritmética".

Uma camada de rede_fixa.json passa por `camada`. A densa é uma conta só. A
conv1D é a mesma conta repetida: os mesmos pesos sobre uma janela de
`entradas` ativações que anda `passo` ativações por posição, `posicoes`
vezes. As ativações de uma sequência ficam posição por posição, com os
canais de cada posição juntos, então a janela é um trecho contíguo.

Duas coisas a mais numa conv1D, as duas opcionais:

  preenche          ativações nulas postas antes e depois das ativações da
                    camada (o preenchimento "same" do Keras: núcleo // 2
                    posições de cada lado, vezes os canais). A janela anda
                    sobre a sequência preenchida.
  vies_por_posicao  o viés é uma lista por posição, [posicoes][saidas], e não
                    uma só. É o que sobra de uma normalização em lote dobrada
                    na conv1D seguinte quando ela tem preenchimento: nas
                    pontas, a parte da janela que cai no preenchimento não
                    leva o termo da normalização.
"""


def cabe(v, bits):
    """v cabe em um inteiro com sinal de `bits` bits?"""
    return -(1 << (bits - 1)) <= v < (1 << (bits - 1))


def satura(v, bits):
    """v limitado à faixa de um inteiro com sinal de `bits` bits"""
    lim = (1 << (bits - 1)) - 1
    return max(-lim - 1, min(lim, v))


def mac(w, x, bits_acc):
    """soma de w[k] * x[k], como o acumulador de hardware/modules/core/mac.v a entrega"""
    acc = 0
    for wk, xk in zip(w, x):
        acc += wk * xk
        # o acumulador do hardware daria a volta em silêncio: aqui é erro
        assert cabe(acc, bits_acc), "o acumulador estourou: aumente bits_acc"
    return acc


def densa(x, W, b, desloca, relu, bits_acc, bits_saida):
    """uma camada densa: y[j] = satura(relu((b[j] + soma de W[j][k] * x[k]) >> desloca))

    W[j] são os pesos da saída j. O viés b[j] está na escala do acumulador
    (a do produto peso * entrada), não na da saída.
    """
    y = []
    for Wj, bj in zip(W, b):
        acc = mac(Wj, x, bits_acc) + bj
        assert cabe(acc, bits_acc), "o acumulador estourou com o viés: aumente bits_acc"
        acc >>= desloca          # corta os bits de baixo (arredonda para menos infinito)
        if relu and acc < 0:
            acc = 0
        y.append(satura(acc, bits_saida))
    return y


def camada(x, c, bits_acc=None, bits_saida=None):
    """uma camada de rede_fixa.json, densa ou conv1D; as larguras, se não vierem, são as da camada"""
    bits_acc = bits_acc or c["bits_acc"]
    bits_saida = bits_saida or c["bits_saida"]
    pre = c.get("preenche", 0)
    if pre:
        x = [0] * pre + list(x[:ativacoes_lidas(c)]) + [0] * pre
    y = []
    for p in range(c.get("posicoes", 1)):
        ini = p * c.get("passo", 0)
        vies = c["vies"][p] if c.get("vies_por_posicao") else c["vies"]
        y += densa(x[ini:ini + c["entradas"]], c["pesos"], vies, c["desloca"], c["relu"],
                   bits_acc, bits_saida)
    return y


def ativacoes_lidas(c):
    """quantas ativações a camada lê da anterior (sem contar o preenchimento)"""
    return (c.get("posicoes", 1) - 1) * c.get("passo", 0) + c["entradas"] - 2 * c.get("preenche", 0)
