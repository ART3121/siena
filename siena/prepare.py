"""siena prepare: a trained Keras or PyTorch model and samples of its input become a network in fixed point.

    siena prepare FOLDER --model MODEL [--weights WEIGHTS] --data DATA [options]

writes FOLDER/rede.json (the network in floating point, read from the model) and FOLDER/rede_fixa.json
(the network in fixed point, with its test samples), the files every target of the network reads.
MODEL is a Keras file (.keras; a .h5 saved whole, as model.save("MODEL.h5") writes it; or .json with
--weights WEIGHTS.h5), read by keras_export.py with numpy and h5py and not Keras; or a PyTorch model,
MODEL.py:NAME with --weights WEIGHTS.pt, read by torch_export.py, which needs torch and runs MODEL.py
(pycheck.py warns first when MODEL.py seems to train at its top level).

What happens:

1. The model becomes rede.json: Dense and Conv1D layers, with BatchNormalization folded in. A PyTorch
   model is checked against itself on random inputs before anything else.
2. DATA holds input samples, as the model takes them in training: .npy (one array), .npz (the array
   X, or the first one; and, optional, y or labels: the class of each sample), or .csv (one sample
   per line, numbers only, an optional header). A sample is a row of N inputs, or a (T, C) array
   for a Keras model whose input is a sequence; it is flattened position by position. For a PyTorch
   model a sample has the shape the model takes, (C, T) for a sequence; the shape comes from the
   array, or from --shape for a .csv. The network reads a sequence position by position, so the
   inputs of a sample are put in that order (ordem_entrada), here and in siena_io.
3. With --normalize, each input is first made (x - mean) / std over the data, and the opposite is
   folded into the first layer: the network computes the same in floating point, and in fixed point
   every input gets the same precision. Only for a first layer Dense. The offset and scale go into
   rede_fixa.json, and siena_io applies them.
4. The ranges: the network in floating point runs over the data, and the largest value each layer
   reaches sets its integer bits; the largest weight of each layer sets the integer bits of its
   weights.
5. The fraction bits: FW for the weights and FA for the activations (the input included). Without
   --fw and --fa, a grid of pairs is tried; for each one the error against the network in floating
   point and the memory it takes are printed, and the cheapest pair within --tolerance is chosen.
   With --word P the weights of every layer take P bits, each layer with its own fraction.
6. The test samples: two corners first (every input at the top, then at the bottom of its range:
   saturation is part of the test), then --samples samples of the data. The outputs are computed
   here in numpy and again by siena's reference model (reference.py), which must agree on every
   integer.

The error. In a classification (the default when the network has more than one output and a
softmax, or labels in the data) it is the fraction of samples whose class differs from the one of
the network in floating point. In a regression it is the mean of |fixed point - floating point|
over the outputs, divided by the standard deviation of the outputs in floating point.

The arithmetic of a layer, as reference.py does it: the weights are W * 2**fw rounded; the bias is
b * 2**(FA + fw) rounded, plus half of 2**fw, so that the shift right of the hardware rounds to the
nearest instead of down; the accumulator is shifted right by fw, goes through ReLU if the layer
has it (or, for a leaky ReLU of slope 2**-k, its negative values are shifted right by k more bits),
and saturates at the integer bits of that layer's output plus FA. A layer that limits its value
(relu6, hard_tanh, hard_sigmoid: "clip") is then limited to lo * 2**FA .. hi * 2**FA, rounded and
kept inside the saturation; the range measured in step 4 already counts the limit. A sigmoid or tanh
reads a table of the curve before the saturation (curves.py): it errs by at most 2**-8 plus half a
step of FA bits, and the error against the network in floating point counts it.
"""
import json
import math
import pathlib
import re

from . import curves, keras_export, pycheck
from .keras_export import need
from .paths import SienaError, mostra
from .reference import ativacoes_lidas, camada as reference_layer

GRID_FW = (6, 8, 10, 12, 14, 16)
GRID_FA = (2, 4, 6, 8, 10)
DEFAULT_TOLERANCE = 1.0      # percent
RANGE_SAMPLES = 100_000      # samples used to measure the ranges
CHUNK = 20_000               # samples per pass of numpy
GRID_SAMPLES = 2_000         # samples used to try each pair of the grid
ERROR_SAMPLES = 20_000       # samples used for the error of the chosen pair
SEED = 2026


# ---------------------------------------------------------------------------------------------
# the data


def read_data(path):
    """the samples as the file holds them (float64, one sample per index of the first axis) and the labels"""
    np = need("numpy")
    path = pathlib.Path(path)
    if not path.exists():
        raise SienaError("%s does not exist" % path)
    labels = None
    if path.suffix == ".npy":
        X = np.load(path)
    elif path.suffix == ".npz":
        d = np.load(path)
        keys = list(d.keys())
        if not keys:
            raise SienaError("%s holds no array" % path.name)
        name = next((k for k in ("X", "x", "inputs", "entradas") if k in keys), keys[0])
        X = d[name]
        lab = next((k for k in ("y", "labels", "label", "classe", "classes") if k in keys and k != name), None)
        labels = d[lab] if lab else None
    elif path.suffix in (".csv", ".txt"):
        first = path.read_text(encoding="utf-8", errors="replace").splitlines()[0] if path.stat().st_size else ""
        sep = "," if "," in first else None
        try:
            [float(v) for v in first.replace(",", " ").split()]
            header = 0
        except ValueError:
            header = 1
        X = np.loadtxt(path, delimiter=sep, skiprows=header, ndmin=2)
    else:
        raise SienaError("%s: give the data as .npy, .npz or .csv" % path.name)
    X = np.asarray(X, dtype=np.float64)
    if X.ndim == 1:
        X = X[:, None]
    return X, labels


def as_rows(X, n_inputs, shape, name):
    """the samples as rows of n_inputs values, checked"""
    np = need("numpy")
    X = X.reshape(len(X), -1)
    if X.shape[1] != n_inputs:
        raise SienaError("%s has samples of %d values, and the model takes %d (input shape %s)"
                         % (name, X.shape[1], n_inputs, shape))
    if len(X) < 10:
        raise SienaError("%s has %d samples: the ranges of the layers need many more (thousands)" % (name, len(X)))
    if not np.isfinite(X).all():
        raise SienaError("%s has values that are not finite (NaN or infinity)" % name)
    return X


def load_data(path, n_inputs, shape):
    """the inputs (samples x n_inputs, float64) and the labels, if the file has them"""
    X, labels = read_data(path)
    return as_rows(X, n_inputs, shape, pathlib.Path(path).name), labels


def parse_shape(text):
    """the shape of one sample: "7" -> (7,), "2x32" -> (2, 32)"""
    try:
        shape = tuple(int(v) for v in re.split("[x,]", str(text).strip()))
    except ValueError:
        raise SienaError("the shape of a sample is like 7 or 2x32, and not %s" % text) from None
    if len(shape) not in (1, 2) or min(shape) < 1:
        raise SienaError("a sample of shape %s: SIENA takes a vector (7) or a sequence of channels by positions "
                         "(2x32)" % text)
    return shape


def is_pytorch(model):
    """a model given as FILE.py:NAME (or a bare .py, to say what is missing)"""
    m = str(model)
    return ".py:" in m or m.endswith(".py")


NO_TORCH = ("a PyTorch model needs torch, and siena was installed without it: run install.sh again with --pytorch "
            "(from a clone: uv tool install --editable \".[pytorch]\"; with pip: pip install torch, in the "
            "environment of siena)")


def load_torch():
    """torch_export, or a message that says what is missing"""
    try:
        import torch  # noqa: F401
    except ImportError:
        raise SienaError(NO_TORCH) from None
    from . import torch_export
    return torch_export


# ---------------------------------------------------------------------------------------------
# the network in numpy


def windows(a, c):
    """the inputs of each position of a layer, [samples, positions, inputs], with the padding"""
    np = need("numpy")
    pad = c.get("preenche", 0)
    a = np.pad(a[:, :c["lidas"]], ((0, 0), (pad, pad)))
    idx = np.arange(c.get("posicoes", 1))[:, None] * c.get("passo", 0) + np.arange(c["entradas"])
    return a[:, idx]


def float_pass(net, X):
    """the output of each layer, in floating point"""
    np = need("numpy")
    outs, a = [], X
    for c in net["camadas"]:
        a = keras_export.activate((windows(a, c) @ c["W"].T + c["b"]).reshape(len(a), -1), c)
        outs.append(a)
    return outs


def largest(net, X):
    """the largest |value| of each layer's output over the samples X"""
    np = need("numpy")
    big = None
    for s in range(0, len(X), CHUNK):
        m = [float(np.abs(o).max()) for o in float_pass(net, X[s:s + CHUNK])]
        big = m if big is None else [max(a, b) for a, b in zip(big, m)]
    return big


def integer_bits(largest):
    """bits left of the point, the sign's included, for |value| <= largest"""
    return max(1, math.floor(math.log2(largest)) + 2) if largest > 0 else 1


def saturate(v, bits):
    np = need("numpy")
    lim = (1 << (bits - 1)) - 1
    return np.clip(v, -lim - 1, lim)


def per_layer(fw, n):
    return list(fw) if isinstance(fw, (list, tuple)) else [fw] * n


def quantize(net, fw, fa):
    """the weights in integers and the biases in the scale of the accumulator, with half a bit"""
    np = need("numpy")
    fws = per_layer(fw, len(net["camadas"]))
    Wq = [np.rint(c["W"] * 2.0 ** f).astype(np.int64) for c, f in zip(net["camadas"], fws)]
    bq = [np.rint(c["b"] * 2.0 ** (fa + f)).astype(np.int64) + (1 << (f - 1)) for c, f in zip(net["camadas"], fws)]
    return Wq, bq


def fixed_input(X, fa, ia0):
    np = need("numpy")
    return saturate(np.rint(X * 2.0 ** fa).astype(np.int64), ia0 + fa)


def leak_shift(c):
    """k of a leaky ReLU of slope 2**-k; 0 for any other activation"""
    return keras_export.slope_shift(c["inclinacao"], c["nome"]) if c["ativacao"] == "leaky_relu" else 0


def clip_bounds(c, fa, bits):
    """[lo, hi] of a layer that limits its value, in integers of the output scale and inside its saturation at
    `bits`; None if the layer does not limit, or if the limits fall outside the saturation"""
    np = need("numpy")
    if c["ativacao"] != "clip":
        return None
    top = 1 << (bits - 1)
    lo, hi = (int(np.rint(v * 2.0 ** fa)) for v in c["limites"])
    lo, hi = max(lo, -top), min(hi, top - 1)
    return None if (lo, hi) == (-top, top - 1) else [lo, hi]


def fixed_pass(net, xq, Wq, bq, fw, fa, ia):
    """the network in 64-bit integers, as reference.py computes it; returns the output integers"""
    np = need("numpy")
    a = xq
    fws = per_layer(fw, len(net["camadas"]))
    for l, c in enumerate(net["camadas"]):
        win = windows(a, c)
        if c.get("vies_por_posicao"):
            acc = np.einsum("npk,ok->npo", win, Wq[l]) + bq[l][None, :, :]
        else:
            acc = win @ Wq[l].T + bq[l]
        acc = acc.reshape(len(a), -1) >> fws[l]
        if c["ativacao"] == "relu":
            acc = np.maximum(acc, 0)
        k = leak_shift(c)
        if k:
            acc = np.where(acc < 0, acc >> k, acc)
        if c["ativacao"] in curves.NAMES:
            acc = curves.fixed(curves.table(c["ativacao"], fa), acc)
        a = saturate(acc, ia[l + 1] + fa)
        bounds = clip_bounds(c, fa, ia[l + 1] + fa)
        if bounds:
            a = np.clip(a, *bounds)
    return a


# ---------------------------------------------------------------------------------------------
# the error and the cost


def error(task, fixed, floating):
    np = need("numpy")
    if task == "classification":
        return float((fixed.argmax(1) != floating.argmax(1)).mean())
    spread = floating.std()
    return float(np.abs(fixed - floating).mean() / (spread if spread > 0 else 1.0))


def error_text(task, e):
    return ("%.2f%% of the classes differ" % (100 * e)) if task == "classification" else \
           ("%.3f%% of the outputs' spread" % (100 * e))


def tolerance_text(task, t):
    return ("at most %g%% of the classes differ" % (100 * t)) if task == "classification" else \
           ("a mean error of at most %g%% of the outputs' spread" % (100 * t))


def fw_text(fw):
    return str(fw) if isinstance(fw, int) else "/".join(str(f) for f in fw)


def widths(net, fw, fa, ia, iw):
    """the bits of the weights and of the activations, and the memory the network takes (bits)"""
    fws = per_layer(fw, len(net["camadas"]))
    wb = [i + f for i, f in zip(iw, fws)]
    ab = [i + fa for i in ia]
    weights = sum(c["W"].size for c in net["camadas"])
    widest = max(ativacoes_lidas(net["camadas"][0]),
                 max(c.get("posicoes", 1) * c["saidas"] for c in net["camadas"]))
    return max(wb), max(ab), weights * max(wb) + 2 * widest * max(ab)


# ---------------------------------------------------------------------------------------------


def fold_normalization(net, X):
    """(x - mean) / std on the data, and the opposite folded into the first (dense) layer"""
    np = need("numpy")
    first = net["camadas"][0]
    if first["tipo"] != "densa":
        raise SienaError("--normalize folds the normalization into the first layer, and here it is a %s: "
                         "leave --normalize out, or normalize the data yourself" % first["tipo"])
    mean, std = X.mean(0), X.std(0)
    std = np.where(std > 0, std, 1.0)
    first["b"] = first["b"] + first["W"] @ mean
    first["W"] = first["W"] * std
    return (X - mean) / std, {"media": mean.tolist(), "desvio": std.tolist()}


def guess_task(net, labels, softmax):
    """the task, and why"""
    last = net["camadas"][-1]
    if last["saidas"] * last.get("posicoes", 1) == 1:
        return "regression", None          # a classification needs two outputs or more
    if softmax:
        return "classification", "the last layer had a softmax"
    if labels is not None and labels.ndim == 1:
        return "classification", "the data has a class per sample"
    return "regression", "no softmax, and no class per sample in the data"


def prepare(folder, model, weights=None, data=None, fw=None, fa=None, word=None, task=None, tolerance=None,
            normalize=False, samples=100, classes=None, shape=None, say=print):
    """writes FOLDER/rede.json and FOLDER/rede_fixa.json; returns what was chosen"""
    np = need("numpy")
    folder = pathlib.Path(folder)
    if (fw is None) != (fa is None) and word is None:
        raise SienaError("give --fw and --fa together, or neither (then they are chosen)")
    if word is not None and fw is not None:
        raise SienaError("--word gives each layer its own weight fraction: leave --fw out")
    if classes and task == "regression":
        raise SienaError("--classes names the classes of a classification, and --task says regression")

    # 1. the model
    pytorch = is_pytorch(model)
    if shape is not None and not pytorch:
        raise SienaError("--shape is for a PyTorch model: a Keras model says the shape of its input")
    raw = labels = checked = None
    if pytorch:
        torch_export = load_torch()
        file = pathlib.Path(str(model).split(".py:")[0] + ".py" if ".py:" in str(model) else str(model))
        trains = pycheck.training_at_top(file)
        if trains:
            say("warning    %s seems to train the network when it runs (line %d: %s), and it runs now to build the "
                "network: keep the training under if __name__ == \"__main__\":" % (file.name, trains[0], trains[1][:60]))
        raw, labels = read_data(data)
        shape_from_data = shape is None
        shape = tuple(raw.shape[1:]) if shape_from_data else tuple(shape)
        if len(shape) not in (1, 2):
            raise SienaError("a sample of %s has shape %s: SIENA takes a vector or a sequence (channels, positions)"
                             % (pathlib.Path(data).name, "x".join(str(d) for d in shape)))
        try:
            net, folded, checked = torch_export.read(str(model), weights and str(weights), shape)
        except SienaError as e:
            if shape_from_data and "does not run on a batch" in str(e):
                raise SienaError("%s. The shape %s is the one of a sample of %s: --shape gives the one the model "
                                 "takes, like 2x32" % (e, "x".join(str(d) for d in shape), pathlib.Path(data).name)) \
                    from None
            raise
        origin = net["origem"]
    else:
        config, weights_fn, origin = keras_export.open_model(model, weights)
        net, folded = keras_export.export(config, weights_fn, origin)
    as_json, lines = keras_export.to_json(net)
    say("model      %s: %s, %d parameters, %d multiplications per sample%s"
        % (origin, keras_export.plural(len(net["camadas"]), "layer"),
           sum(c["W"].size + np.asarray(c["b"]).size for c in net["camadas"]), keras_export.products(net),
           ", %s folded" % keras_export.plural(folded, "batch normalization") if folded else ""))
    for line in lines:
        say("           " + line)
    if checked:
        say("           checked against the PyTorch model on %d random inputs: a difference of at most %.1e in "
            "outputs up to %.3g" % (torch_export.CHECKS, checked[0], checked[1]))
    if net.get("ordem_entrada"):
        say("           the network reads the sequence position by position, the channels of a position together: "
            "the inputs of each sample of the data are put in that order, and siena_io does the same")
    if net.get("ordem_saida"):
        say("           the outputs leave position by position: siena_io puts them back in the order of the model")
    softmax = False
    for k, c in enumerate(net["camadas"]):
        act = c["ativacao"]
        if act == "softmax" and k == len(net["camadas"]) - 1:
            softmax = True
            c["ativacao"] = "linear"
            say("           the softmax of the last layer is left out: it does not change which output is the largest")
        elif act not in ("relu", "linear", "clip", "leaky_relu") + curves.NAMES:
            raise SienaError("layer %s has activation %s; SIENA takes %s"
                             % (c["nome"], act, keras_export.ACTIVATIONS))
        c["lidas"] = ativacoes_lidas(c)
    n_out = net["camadas"][-1]["saidas"] * net["camadas"][-1].get("posicoes", 1)

    # 2. the data
    if raw is None:
        X, labels = load_data(data, net["entradas"], net["forma_entrada"])
    else:
        X = as_rows(raw, net["entradas"], "x".join(str(d) for d in shape), pathlib.Path(data).name)
        if net.get("ordem_entrada"):
            X = X[:, np.asarray(net["ordem_entrada"])]
    rng = np.random.default_rng(SEED)
    order = rng.permutation(len(X))
    why = None
    if task is None and classes:
        task, why = "classification", "--classes names its classes"
    if task is None:
        task, why = guess_task(net, labels, softmax)
    if task == "classification" and n_out < 2:
        raise SienaError("a classification needs more than one output, and this network has 1: use --task regression")
    say("data       %s: %d samples of %d inputs; a %s with %s%s"
        % (pathlib.Path(data).name, len(X), X.shape[1], task, keras_export.plural(n_out, "output"),
           " (%s; --task changes it)" % why if why else ""))
    entry = {"forma": net["forma_entrada"]}
    if pytorch:
        entry["pytorch"] = True
        if net.get("ordem_entrada"):
            entry["ordem"] = net["ordem_entrada"]
    if normalize:
        X, entry["normaliza"] = fold_normalization(net, X)
        say("normalize  every input becomes (x - mean) / std of the data; the opposite goes into the first layer")

    # 3. the ranges
    measured = X[order[:RANGE_SAMPLES]]
    ia = [integer_bits(float(np.abs(measured).max()))] + [integer_bits(v) for v in largest(net, measured)]
    iw = [integer_bits(float(np.abs(c["W"]).max())) for c in net["camadas"]]
    say("ranges     integer bits, the sign's included, over %d samples: input %d; %s"
        % (len(measured), ia[0], ", ".join("%s %d (weights %d)" % (c["nome"], i, w)
                                          for c, i, w in zip(net["camadas"], ia[1:], iw))))

    # 4. the fraction bits
    tolerance = (DEFAULT_TOLERANCE if tolerance is None else tolerance) / 100.0
    if word is not None:
        fws = [word - i for i in iw]
        if min(fws) < 1:
            k = fws.index(min(fws))
            raise SienaError("the weights of layer %s need %d integer bits: --word must be more than that"
                             % (net["camadas"][k]["nome"], iw[k]))
        candidates = [(fws, f) for f in ([fa] if fa is not None else GRID_FA)]
    elif fw is not None:
        candidates = [(fw, fa)]
    else:
        candidates = [(f, a) for f in GRID_FW for a in GRID_FA]
    if len(candidates) > 1:
        grid_x = X[order[:GRID_SAMPLES]]
        grid_float = float_pass(net, grid_x)[-1]
        rows = []
        for fw_, fa_ in candidates:
            Wq, bq = quantize(net, fw_, fa_)
            y = fixed_pass(net, fixed_input(grid_x, fa_, ia[0]), Wq, bq, fw_, fa_, ia) / 2.0 ** fa_
            rows.append((fw_, fa_) + widths(net, fw_, fa_, ia, iw) + (error(task, y, grid_float),))
        within = [r for r in rows if r[5] <= tolerance]
        pick = min(within, key=lambda r: (r[4], r[3], r[5])) if within else min(rows, key=lambda r: (r[5], r[4]))
        shown = sorted(within, key=lambda r: r[4])[:5] if within else sorted(rows, key=lambda r: r[5])[:5]
        if pick not in shown:
            shown = [pick] + shown[:4]
        # and the cheapest that did not make it, to show what a smaller memory costs
        shown += sorted((r for r in rows if r[5] > tolerance and r[4] < pick[4]), key=lambda r: -r[4])[:2]
        say("fraction   the fraction bits tried against the network in floating point, on %d samples (the "
            "cheapest %s):" % (len(grid_x), "within the tolerance" if within else "of least error"))
        say("              %-8s %3s  %11s  %15s  %13s  %s" % ("FW", "FA", "weight bits", "activation bits",
                                                             "memory (kbit)", "error"))
        for r in sorted(shown, key=lambda r: r[4]):
            say("           %s %-8s %3d  %11d  %15d  %13.1f  %s%s" % (
                "->" if r is pick else "  ", fw_text(r[0]), r[1], r[2], r[3], r[4] / 1000.0, error_text(task, r[5]),
                ", over the tolerance" if r[5] > tolerance and within else ""))
        if within:
            say("           chosen: the least memory with %s (--tolerance); --fw and --fa choose by hand"
                % tolerance_text(task, tolerance))
        else:
            say("           none has %s: chosen the least error. A larger --tolerance, or --word, gives more "
                "choices" % tolerance_text(task, tolerance))
        fw, fa = pick[0], pick[1]
    else:
        fw, fa = candidates[0]

    # 5. the network in fixed point, and the test samples
    fws = per_layer(fw, len(net["camadas"]))
    Wq, bq = quantize(net, fw, fa)
    layers = []
    for l, c in enumerate(net["camadas"]):
        bits_e = ia[l] + fa
        bits_w = max(iw[l] + fws[l], int(np.abs(Wq[l]).max()).bit_length() + 1)
        bits_acc = max(bits_e + bits_w + math.ceil(math.log2(c["entradas"])) + 1,
                       int(np.abs(bq[l]).max()).bit_length() + 2)
        d = {"nome": c["nome"], "entradas": c["entradas"], "saidas": c["saidas"], "bits_entrada": bits_e,
             "bits_peso": bits_w, "bits_saida": ia[l + 1] + fa, "bits_acc": bits_acc, "desloca": fws[l],
             "relu": c["ativacao"] == "relu", "pesos": Wq[l].tolist(), "vies": bq[l].tolist()}
        if leak_shift(c):
            d["vaza"] = leak_shift(c)
        bounds = clip_bounds(c, fa, d["bits_saida"])
        if bounds:
            d["corta"] = bounds
        if c["ativacao"] in curves.NAMES:
            d["curva"] = curves.table(c["ativacao"], fa)
        if c.get("posicoes", 1) > 1:
            d.update(posicoes=c["posicoes"], passo=c["passo"])
        for key in ("preenche", "vies_por_posicao"):
            if c.get(key):
                d[key] = c[key]
        layers.append(d)

    top = 1 << (ia[0] + fa - 1)
    corners = np.array([[top - 1] * X.shape[1], [-top] * X.shape[1]], dtype=np.int64)
    test_x = np.vstack([corners, fixed_input(X[order[:samples]], fa, ia[0])])
    test_y = fixed_pass(net, test_x, Wq, bq, fw, fa, ia)
    differ = 0
    try:
        for x, y in zip(test_x.tolist(), test_y.tolist()):
            a = x
            for c in layers:
                a = reference_layer(a, c)
            differ += a != y
    except AssertionError as e:
        raise SienaError("the reference model stopped on a test sample (%s): a bug in siena prepare" % e) from None
    if differ:
        raise SienaError("the reference model and numpy disagree on %d test samples: a bug in siena prepare" % differ)

    final_x = X[order[:ERROR_SAMPLES]]
    final_float = np.vstack([float_pass(net, final_x[s:s + CHUNK])[-1] for s in range(0, len(final_x), CHUNK)])
    final = np.vstack([fixed_pass(net, fixed_input(final_x[s:s + CHUNK], fa, ia[0]), Wq, bq, fw, fa, ia)
                       for s in range(0, len(final_x), CHUNK)]) / 2.0 ** fa
    e = error(task, final, final_float)
    accuracy = None
    if task == "classification" and labels is not None and labels.ndim == 1 and len(labels) == len(X) \
            and np.issubdtype(labels.dtype, np.integer):
        lab = labels[order[:ERROR_SAMPLES]]
        model_index = np.asarray(net["ordem_saida"]) if net.get("ordem_saida") else np.arange(n_out)
        accuracy = (float((model_index[final_float.argmax(1)] == lab).mean()),
                    float((model_index[final.argmax(1)] == lab).mean()))

    out = {"origem": "%s, siena prepare with %s" % (origin, pathlib.Path(data).name),
           "fracao_pesos": fw, "fracao_ativacoes": fa, "camadas": layers, "jatos": test_x.tolist(),
           "entrada": entry, "saida_float": float_pass(net, test_x / 2.0 ** fa)[-1].tolist()}
    out_info = {}
    if classes:
        if len(classes) != n_out:
            raise SienaError("--classes gives %d names, and the network has %d outputs" % (len(classes), n_out))
        out_info["classes"] = list(classes)
    if net.get("ordem_saida"):
        out_info["ordem"] = net["ordem_saida"]
    if out_info:
        out["saida"] = out_info
    if accuracy:
        out["acuracia"] = {"float": accuracy[0], "fixo": accuracy[1]}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "rede.json").write_text(json.dumps(as_json), encoding="utf-8")
    (folder / "rede_fixa.json").write_text(json.dumps(out), encoding="utf-8")

    say("fixed      FW = %s, FA = %d; on %d samples, against the network in floating point: %s%s%s"
        % (fw_text(fw), fa, len(final_x), error_text(task, e),
           ", more than the tolerance (%s)" % tolerance_text(task, tolerance) if e > tolerance else "",
           "; accuracy %.2f%% in floating point, %.2f%% in fixed point" % (100 * accuracy[0], 100 * accuracy[1])
           if accuracy else ""))
    say("           %-16s %6s %6s %6s %6s %6s" % ("layer", "input", "weight", "output", "acc", "shift"))
    for c in layers:
        say("           %-16s %6d %6d %6d %6d %6d" % (c["nome"], c["bits_entrada"], c["bits_peso"], c["bits_saida"],
                                                     c["bits_acc"], c["desloca"]))
    say("written    %s and %s: %d test samples (2 corners, %d of the data), the same in numpy and in the "
        "reference model" % (mostra(folder / "rede.json"), mostra(folder / "rede_fixa.json"), len(test_x),
                             len(test_x) - 2))
    return {"fw": fw, "fa": fa, "task": task, "error": e, "samples": len(test_x)}
