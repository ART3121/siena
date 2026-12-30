"""The activations that are curves, sigmoid and tanh: a small table in the hardware.

The other activations SIENA takes are straight lines cut somewhere (ReLU, leaky ReLU, clip), which
the hardware does with a comparison or a shift. A curve has to be written down as a table. A table
of every input would be too large (an 18-bit activation has 262144 of them), so this one is small:

  - the curve is symmetric about a point, f(-x) = M - f(x), with M = 1 for the sigmoid and 0 for
    tanh: the table holds x >= 0 only, and a negative x reads it at -x and gives M minus the value;
  - past a reach R the curve is flat: the sigmoid at 8 is 0.99966 and tanh at 4 is 0.99933, so from
    there on the value is the top, 1;
  - the input loses its low bits before it reads the table, down to a step of 2**-5 for the sigmoid
    and 2**-7 for tanh, whose slope is 4 times larger: the step then costs at most 2**-8 = 0.0039
    (the slope times half the step), and the rounding of the value to FA bits adds 2**-(FA + 1).

So the table has R * 2**min(FA, step bits) entries, at most 256 for the sigmoid and 512 for tanh,
however wide the activations are, and always a power of 2. Entry i covers the inputs i * 2**D to
i * 2**D + 2**D - 1, D = FA - step bits (or 0) being the bits dropped, and holds the mean of the
curve at the two ends, rounded to FA bits: for a curve that only goes up, the value that errs least
over what the entry covers.

In rede_fixa.json a layer with a curve carries "curva": {"funcao", "tabela", "descarta" (D), "topo"
(1 in the output scale), "espelho" (M in the output scale)}. reference.py computes it from there,
in integers; hardware/modules/common/curve.v is the same in the hardware.
"""
import math

# name: (the curve, M, the reach R, the bits of the step)
CURVES = {"sigmoid": (lambda x: 0.5 * (1.0 + math.tanh(0.5 * x)), 1.0, 8, 5),
          "tanh": (math.tanh, 0.0, 4, 7)}
NAMES = tuple(CURVES)


def rounded(v):
    """to the nearest integer, halves up (round() would take halves to the even one)"""
    return math.floor(v + 0.5)


def table(name, fa):
    """the "curva" of a layer whose activation is `name`, with FA fraction bits"""
    f, mirror, reach, step = CURVES[name]
    drop = max(0, fa - step)
    one = 1 << fa
    entries = reach << (fa - drop)
    values = [rounded((f((i << drop) / one) + f((((i + 1) << drop) - 1) / one)) / 2 * one) for i in range(entries)]
    return {"funcao": name, "tabela": values, "descarta": drop, "topo": one, "espelho": rounded(mirror * one)}


def floating(name, a):
    """the curve on a (numpy), in floating point"""
    import numpy as np
    return 0.5 * (1.0 + np.tanh(0.5 * a)) if name == "sigmoid" else np.tanh(a)


def fixed(c, acc):
    """the curve c of rede_fixa.json on acc (numpy integers), as reference.curva computes it"""
    import numpy as np
    t = np.asarray(c["tabela"] + [c["topo"]], dtype=np.int64)
    a = np.abs(acc)
    p = t[np.minimum(a >> c["descarta"], len(c["tabela"]))]
    return np.where(acc < 0, c["espelho"] - p, p)


def hardware(c):
    """the parameters of curve.v for the curve c: index bits, bits dropped, bits of an entry, top,
    mirror, and the table as one Verilog number (entry i at bits [i * TW +: TW])"""
    t = c["tabela"]
    ixb = len(t).bit_length() - 1
    assert len(t) == 1 << ixb, "a curve table of %d entries" % len(t)
    tw = max(1, max(t + [c["topo"], c["espelho"]]).bit_length())
    number = sum(v << (i * tw) for i, v in enumerate(t))
    return {"IXB": ixb, "D": c["descarta"], "TW": tw, "TOP": c["topo"], "MIRROR": c["espelho"],
            "TABLE": "%d'h%0*x" % (len(t) * tw, -(-len(t) * tw // 4), number)}


def instance_lines(layer):
    """the curve parameters of a dataflow layer instance (dense, stream_layer), or none without a curve"""
    if not layer.get("curva"):
        return []
    h = hardware(layer["curva"])
    return ["        .CURVE(1),"] + ["        .%s(%s)," % (p, h[k]) for p, k in (
        ("CIXB", "IXB"), ("CD", "D"), ("CTW", "TW"), ("CTOP", "TOP"), ("CMIR", "MIRROR"), ("CTAB", "TABLE"))]
