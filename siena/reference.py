"""The reference model in fixed point.

Python integers only, no floating point: what these functions return is the
right answer, and the Verilog must give the same bits. The arithmetic is
described in docs/notes/pre_projeto.md, section "Aritmética".

A layer of rede_fixa.json goes through `camada`. A dense layer is one
computation. A conv1D is the same computation repeated: the same weights over
a window of `entradas` activations that moves `passo` activations per
position, `posicoes` times. The activations of a sequence are stored position
by position, with the channels of each position together, so the window is a
contiguous stretch.

Two more things in a conv1D, both optional:

  preenche          zero activations put before and after the layer's
                    activations (Keras "same" padding: kernel // 2 positions
                    on each side, times the channels). The window moves over
                    the padded sequence.
  vies_por_posicao  the bias is one list per position, [posicoes][saidas],
                    and not a single one. It is what is left of a batch
                    normalization folded into the next conv1D when that one
                    pads: at the ends, the part of the window that falls in
                    the padding does not take the normalization term.

The activation of a layer, in this order, after the shift:

  relu              negative values become zero
  vaza              k: negative values are shifted right by k bits, a leaky
                    ReLU of slope 2**-k (and floor, like the shift)
  curva             a sigmoid or tanh, as a table over the absolute value
                    (na_curva, below; curves.py writes the table)
  (the saturation at bits_saida)
  corta             [lo, hi]: the value is limited to lo..hi, integers in the
                    scale of the output. ReLU6, hard tanh and hard sigmoid are
                    this, the last with its slope and offset folded into the
                    weights and bias.

The saturation comes before corta and after vaza and curva: a leaky ReLU
and a curve take the value before it saturates.

The keys of rede_fixa.json (camadas, entradas, saidas, pesos, vies, ...) are
still in Portuguese: the file format is shared with the preparation scripts
of tools/.
"""


def cabe(v, bits):
    """v cabe em um inteiro com sinal de `bits` bits?"""
    return -(1 << (bits - 1)) <= v < (1 << (bits - 1))


def satura(v, bits):
    """v limitado à faixa de um inteiro com sinal de `bits` bits"""
    lim = (1 << (bits - 1)) - 1
    return max(-lim - 1, min(lim, v))


def mac(w, x, bits_acc):
    """soma de w[k] * x[k], como o acumulador de hardware/modules/npu/mac.v a entrega"""
    acc = 0
    for wk, xk in zip(w, x):
        acc += wk * xk
        # o acumulador do hardware daria a volta em silêncio: aqui é erro
        assert cabe(acc, bits_acc), "o acumulador estourou: aumente bits_acc"
    return acc


def na_curva(v, c):
    """a curva c de rede_fixa.json em v: a tabela em |v| sem os `descarta` bits de baixo, e o topo
    além dela; para v negativo, espelho menos esse valor"""
    a = -v if v < 0 else v
    i = a >> c["descarta"]
    p = c["tabela"][i] if i < len(c["tabela"]) else c["topo"]
    return c["espelho"] - p if v < 0 else p


def densa(x, W, b, desloca, relu, bits_acc, bits_saida, vaza=0, corta=None, curva=None):
    """uma camada densa: y[j] = corta(satura(na_curva(vaza(relu((b[j] + soma de W[j][k] * x[k]) >> desloca)))))

    W[j] são os pesos da saída j. O viés b[j] está na escala do acumulador
    (a do produto peso * entrada), não na da saída. vaza, curva e corta são
    as ativações da docstring do módulo; sem elas, a conta de sempre.
    """
    y = []
    for Wj, bj in zip(W, b):
        acc = mac(Wj, x, bits_acc) + bj
        assert cabe(acc, bits_acc), "o acumulador estourou com o viés: aumente bits_acc"
        acc >>= desloca          # corta os bits de baixo (arredonda para menos infinito)
        if relu and acc < 0:
            acc = 0
        if vaza and acc < 0:
            acc >>= vaza
        if curva:
            acc = na_curva(acc, curva)
        acc = satura(acc, bits_saida)
        if corta:
            acc = max(corta[0], min(corta[1], acc))
        y.append(acc)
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
                   bits_acc, bits_saida, c.get("vaza", 0), c.get("corta"), c.get("curva"))
    return y


def ativacoes_lidas(c):
    """quantas ativações a camada lê da anterior (sem contar o preenchimento)"""
    return (c.get("posicoes", 1) - 1) * c.get("passo", 0) + c["entradas"] - 2 * c.get("preenche", 0)
