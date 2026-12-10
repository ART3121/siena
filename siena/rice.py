"""Weights stored Rice-coded, without loss, and decoded in hardware (compress_weights).

The NPU with one MAC and the network fixed in memory reads the weights of a
layer in order, and a conv1D goes back to the layer's first weight at every
position (hardware/modules/npu/npu_agu.v). In that order the weights can be
kept as a stream of variable-length codes and decoded as the MAC asks for
them (hardware/modules/npu/compress_weights/). No weight changes: the
decoder gives back the same integers, and the test stays bit for bit.

The code. A weight w becomes u = 2w (w >= 0) or -2w - 1 (w < 0), a number
without sign that is small when |w| is small. With the layer's parameter k,
q = u >> k:

  q < QE    q ones, a zero, then the k low bits of u
  q >= QE   QE ones (the escape), then u whole, in WB bits

compress() picks for each layer the k that gives the fewest bits, and for
the network the QE that gives the fewest words. Every layer starts on a word
of its own (WORD bits: 512 x 20 is a configuration of the M10K), so the
decoder can go back to it; a table gives, per layer, k and that word.

The cycles. A weight takes, in the serial decoder (decode_bits = 1), as many
cycles as the bits of its code; in the window decoder (decode_bits = CH),
q + 1 + ceil(k / CH), or QE + ceil(WB / CH) for an escape. Each time the
decoder starts a layer over it spends RESTART more. With these numbers
npu_fixed.latencia_rice() gave the latency the simulation of tile_cnn
measured, to the cycle, for decode_bits 1, 2, 4 and 8
(experiments/compressao_pesos).
"""
from .paths import SienaError

WORD = 20
DECODE_BITS = (1, 2, 4, 8)
QE_RANGE = range(2, 17)
RESTART = {"serial": 2, "window": 3}


def zigzag(w):
    return 2 * w if w >= 0 else -2 * w - 1


def code_bits(u, k, qe, wb):
    """the bits of the code of u"""
    q = u >> k
    return q + 1 + k if q < qe else qe + wb


def cycles(u, k, qe, wb, ch):
    """the cycles the decoder takes for the code of u, reading ch bits per cycle after the prefix"""
    if ch == 1:
        return code_bits(u, k, qe, wb)
    q = u >> k
    return q + 1 + -(-k // ch) if q < qe else qe + -(-wb // ch)


def best_k(us, qe, wb):
    return min(range(wb), key=lambda k: sum(code_bits(u, k, qe, wb) for u in us))


def encode(layers, wb, qe):
    """layers: the weights of each layer, in the order the NPU reads them. Returns the stream words and,
    per layer, (k, first word)"""
    words, table = [], []
    for weights in layers:
        us = [zigzag(w) for w in weights]
        k = best_k(us, qe, wb)
        bits = []
        for u in us:
            q = u >> k
            if q < qe:
                bits += [1] * q + [0] + [(u >> (k - 1 - i)) & 1 for i in range(k)]
            else:
                bits += [1] * qe + [(u >> (wb - 1 - i)) & 1 for i in range(wb)]
        bits += [0] * (-len(bits) % WORD)
        table.append((k, len(words)))
        words += [int("".join(map(str, bits[i:i + WORD])), 2) for i in range(0, len(bits), WORD)]
    return words, table


def decode(words, table, counts, wb, qe):
    """the way back, to check the stream"""
    out = []
    for (k, first), n in zip(table, counts):
        bits = "".join(format(p, "0%db" % WORD) for p in words[first:])
        i = 0
        for _ in range(n):
            q = 0
            while q < qe and bits[i] == "1":
                q, i = q + 1, i + 1
            if q == qe:
                u, i = int(bits[i:i + wb], 2), i + wb
            else:
                i += 1
                u = (q << k) | (int(bits[i:i + k], 2) if k else 0)
                i += k
            out.append(u >> 1 if u % 2 == 0 else -(u >> 1) - 1)
    return out


def compress(layers, wb):
    """the stream of a network: {"words", "table", "qe", "k"}, checked against the weights"""
    if wb > 31:
        raise SienaError("compress_weights: the decoder counts the bits of a weight in 5 bits, and these "
                         "weights have %d" % wb)
    qe = min(QE_RANGE, key=lambda qe: len(encode(layers, wb, qe)[0]))
    words, table = encode(layers, wb, qe)
    assert decode(words, table, [len(p) for p in layers], wb, qe) == [w for p in layers for w in p], \
        "the Rice stream does not decode to the weights"
    return {"words": words, "table": table, "qe": qe, "k": [k for k, _ in table]}


def layer_cycles(weights, k, qe, wb, ch):
    """the cycles the decoder takes for one pass over a layer's weights"""
    return sum(cycles(zigzag(w), k, qe, wb, ch) for w in weights)
