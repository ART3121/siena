"""A Keras model read straight from its files, without Keras: the network in floating point (rede.json).

    open_model(MODEL.keras)              Keras 3: one file
    open_model(MODEL.h5)                 one HDF5 file with both, as model.save("MODEL.h5") writes it
    open_model(MODEL.json, WEIGHTS.h5)   Keras 2: the architecture and the weights apart

Needs numpy and h5py (the weights are HDF5). The layers it takes:

  Dense               with or without bias (without, the bias is zero)
  Conv1D              channels last, no dilation; padding "valid", or "same" with stride 1 and an
                      odd kernel; with or without bias
  Activation, ReLU, LeakyReLU
                      become the activation of the layer before (the activations below)
  BatchNormalization  disappears: folded into the weights and bias of a neighbour (below)
  AveragePooling1D, GlobalAveragePooling1D
                      disappear: folded into the weights of the next layer (below)
  Reshape, Flatten    only change the shape; the order of the activations stays (position by
                      position, with the channels of a position together)
  Dropout             does nothing at inference

The activations: relu; linear; softmax (only at the end; siena prepare leaves it out); relu6,
hard_tanh and a ReLU with max_value, which limit the value to a range ("clip", with "limites": [lo,
hi]); hard_sigmoid, which is clip to [0, 1] after x / 6 + 0.5 (0.2 x + 0.5 in Keras 2), the slope
and offset folded into the weights and bias of the layer; and a leaky ReLU whose slope is a power of
2, 2**-k ("leaky_relu", with "inclinacao"), which the hardware does with a shift; sigmoid and tanh,
which the hardware reads from a small table (curves.py). The other curves (elu, gelu, swish...) are
not taken yet.

An average pooling is a sum of activations times 1 / pool size, and comes after the activation of
the layer before: it goes into the next layer (Dense or Conv1D), whose weights are spread over the
positions the pooling averaged. A Conv1D of kernel k and stride t after a pooling of size p and
stride s becomes one of kernel (k - 1) s + p and stride t s over the sequence before the pooling.
The hardware never sees the pooling: no extra multiplication and no extra rounding. Only padding
"valid"; a Conv1D with padding "same" after it needs p <= s. A global average pooling is a pooling of
the whole sequence. Between the pooling and the next layer only Flatten, Dropout and
BatchNormalization may come (a normalization commutes with an average): an activation there would
have to come before the pooling.

A batch normalization is y = scale * z + shift on each channel, scale = gamma / sqrt(variance +
epsilon) and shift = beta - mean * scale. Right after a layer without activation it goes into that
layer: W and the bias are multiplied by the scale, and the shift adds to the bias. After the
activation it goes into the next layer: each weight is multiplied by the scale of the channel it
reads, and the bias gains the sum of the weights times the shift. If the next one is a Conv1D with
padding, the windows at the ends have fewer terms, and the bias becomes one per position
("vies_por_posicao"): Keras pads with zeros after the normalization, and the padding does not take
the shift. Both folds are exact in floating point, up to rounding.

The format of rede.json (its keys are in Portuguese, shared with the scripts of tools/):
  {"origem": ..., "entradas": N, "forma_entrada": [dims of one sample],
   "camadas": [{"nome", "tipo": "densa" or "conv1d", "entradas", "saidas", "ativacao",
                "pesos": [saidas][entradas], "vies": [saidas]}]}
In a conv1d, "entradas" is the window (kernel x channels), "posicoes" and "passo" say how it moves
(the step in activations), "preenche" is the number of zero activations on each side, and with
"vies_por_posicao" the bias is [posicoes][saidas]. "ativacao" is relu, linear, softmax, clip (with
"limites": [lo, hi]), leaky_relu (with "inclinacao", the slope of the negative side), sigmoid or
tanh.
"""
import io
import json
import pathlib
import zipfile

from . import curves
from .paths import SienaError

SUPPORTED = ("Dense, Conv1D, BatchNormalization, Activation, ReLU, LeakyReLU, AveragePooling1D, "
             "GlobalAveragePooling1D, Reshape, Flatten, Dropout")
ACTIVATIONS = ("relu, relu6, hard_tanh, hard_sigmoid, a leaky ReLU of slope 2**-k, sigmoid, tanh, linear, and "
               "softmax at the end")
# curves that would need a table of their own in the hardware, which SIENA does not have yet
TABLE = ("elu", "selu", "gelu", "silu", "swish", "softplus", "softsign", "mish", "exponential",
         "hard_silu", "hard_swish", "log_sigmoid", "celu", "glu")


def need(module):
    """numpy or h5py, with a message that says how to get it"""
    try:
        return __import__(module)
    except ImportError:
        raise SienaError("siena prepare needs %s, which comes with siena: install siena again "
                         "(`uv tool install --editable .`, in the clone), or `pip install numpy h5py` "
                         "where siena runs" % module) from None


def weights_in(h5, name):
    """the datasets of layer `name` (kernel, bias, gamma...), wherever Keras put them"""
    np = need("numpy")
    found = {}

    def visit(path, obj):
        if obj.__class__.__name__ == "Dataset" and ("/" + path + "/").find("/" + name + "/") >= 0:
            found[path.rsplit("/", 1)[-1].split(":")[0]] = obj[()].astype(np.float64)

    h5.visititems(visit)
    return found


# the order of the variables of each layer in a Keras 3 file (layers/NAME/vars/N)
KERAS3_ORDER = {
    "Dense": ("kernel", "bias"),
    "Conv1D": ("kernel", "bias"),
    "BatchNormalization": ("gamma", "beta", "moving_mean", "moving_variance"),
}


def snake(class_name):
    """the name Keras 3 gives a layer of this class in the weights file, before the counter"""
    import re
    name = re.sub(r"\W+", "", class_name)
    name = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub("([a-z])([A-Z])", r"\1_\2", name).lower()


def keras3_paths(config):
    """for each layer of the config, by its name, where a Keras 3 file keeps its weights. The file does not
    use the name of the layer: it uses the class, with a counter per class in the order of the layers
    (dense, dense_1, ...). A model built after others in the same session, or with named layers, has other
    names in its config"""
    paths, seen = {}, {}
    for layer in layers_of(config):
        base = snake(layer["class_name"])
        n = seen.get(base, -1) + 1
        seen[base] = n
        paths[layer["config"].get("name", base)] = base if n == 0 else "%s_%d" % (base, n)
    return paths


def weights_keras3(h5, name, kind, paths=None):
    np = need("numpy")
    try:
        group = h5["layers/%s/vars" % (paths or {}).get(name, name)]
    except KeyError:
        raise SienaError("the model file has no weights for layer %s" % name) from None
    names = KERAS3_ORDER[kind]
    if kind in ("Dense", "Conv1D") and len(group) == 1:
        names = names[:1]                   # use_bias=False: the kernel only
    if len(group) != len(names):
        raise SienaError("layer %s: expected %d variables (%s), the file has %d"
                         % (name, len(names), ", ".join(names), len(group)))
    return {n: group[str(i)][()].astype(np.float64) for i, n in enumerate(names)}


H5 = (".h5", ".hdf5")


def whole_h5(h5py, path):
    """the architecture kept in an HDF5 model file (model.save("MODEL.h5")), or None: a file of weights only
    has no model_config"""
    try:
        with h5py.File(path, "r") as f:
            text = f.attrs.get("model_config")
    except OSError:
        return None
    if text is None:
        return None
    return json.loads(text.decode("utf-8") if isinstance(text, bytes) else text)


def open_whole_h5(h5py, model):
    """a model saved whole in one HDF5 file: the architecture in the attribute model_config, the weights in
    the group model_weights (the optimizer's, when kept, are in another group and are not read)"""
    config = whole_h5(h5py, model)
    if config is None:
        raise SienaError("%s holds weights only, not the architecture: give the architecture too (MODEL.json, with "
                         "--weights %s), or save the model whole (model.save(\"MODEL.keras\"))" % (model.name, model.name))
    h5 = h5py.File(model, "r")
    group = h5["model_weights"] if "model_weights" in h5 else h5
    return config, lambda name, kind: weights_in(group, name), model.name


def open_model(model, weights=None):
    """the model's configuration, a function weights(name, kind) and where it came from"""
    h5py = need("h5py")
    model = pathlib.Path(model)
    if not model.exists():
        raise SienaError("%s does not exist" % model)
    if weights is None and model.suffix.lower() in H5:
        return open_whole_h5(h5py, model)
    if weights is None:
        if model.suffix != ".keras":
            raise SienaError("%s: give a Keras 3 file (.keras), a model saved whole in one .h5, or a Keras 2 "
                             "architecture (.json) with its weights (--weights WEIGHTS.h5)" % model.name)
        try:
            z = zipfile.ZipFile(model)
            config = json.loads(z.read("config.json"))
            h5 = h5py.File(io.BytesIO(z.read("model.weights.h5")), "r")
        except (zipfile.BadZipFile, KeyError) as e:
            raise SienaError("%s is not a Keras 3 file: %s" % (model.name, e)) from None
        paths = keras3_paths(config)
        return config, lambda name, kind: weights_keras3(h5, name, kind, paths), model.name
    weights = pathlib.Path(weights)
    if not weights.exists():
        raise SienaError("%s does not exist" % weights)
    config = json.loads(model.read_text(encoding="utf-8"))
    h5 = h5py.File(weights, "r")
    return config, lambda name, kind: weights_in(h5, name), "%s with %s" % (model.name, weights.name)


def one(v):
    """Keras keeps the kernel, stride and dilation of a Conv1D as a list of one number"""
    return v[0] if isinstance(v, (list, tuple)) else v


def layers_of(config):
    """the layers of a Sequential model, or of a Functional one that is a chain"""
    c = config.get("config", config)
    layers = c.get("layers")
    if layers is None:
        raise SienaError("the model has no list of layers: only Sequential models and chains of layers are read")
    return layers


def slope_shift(slope, name):
    """k of a leaky ReLU of slope 2**-k; anything else stops with a message"""
    import math
    if slope == 0:
        return 0
    k = -math.log2(slope) if 0 < slope < 1 else None
    if k is None or k != int(k):
        near = 2.0 ** -max(1, round(-math.log2(slope))) if 0 < slope < 1 else None
        raise SienaError("layer %s: a leaky ReLU of slope %g. SIENA takes a slope that is a power of 2 (0.5, 0.25, "
                         "0.125...), which the hardware does with a shift%s"
                         % (name, slope, "; train it with %g, the nearest" % near if near else ""))
    return int(k)


def activation_of(value, name, keras2=False):
    """what an activation of a Keras config is: {"ativacao": ..., and "limites" or "inclinacao"}, and
    for hard_sigmoid "afim": (a, c), the a x + c that comes before the clip. `value` is a name, or a
    dict: the one Keras 3 writes for a function, or the one torch_export writes ({"siena": ...})"""
    if isinstance(value, dict):
        if "siena" in value:
            d = {"ativacao": value["siena"]}
            d.update({k: v for k, v in value.items() if k in ("limites", "inclinacao", "afim")})
            if d["ativacao"] == "leaky_relu":
                slope_shift(d["inclinacao"], name)
            return d
        inner = value.get("config")
        value = inner if isinstance(inner, str) else value.get("class_name")
    act = value or "linear"
    if act in ("linear", "relu", "softmax", "log_softmax", "sigmoid", "tanh"):
        return {"ativacao": "softmax" if act == "log_softmax" else act}
    if act == "relu6":
        return {"ativacao": "clip", "limites": [0.0, 6.0]}
    if act == "hard_tanh":
        return {"ativacao": "clip", "limites": [-1.0, 1.0]}
    if act == "hard_sigmoid":
        return {"ativacao": "clip", "limites": [0.0, 1.0], "afim": (0.2, 0.5) if keras2 else (1.0 / 6.0, 0.5)}
    if act == "leaky_relu":
        slope_shift(0.2, name)              # the slope of the function in Keras 3: stops with the message
    if act in TABLE:
        raise SienaError("layer %s: activation %s needs a table of its own in the hardware, which SIENA does not "
                         "have yet; it takes %s" % (name, act, ACTIVATIONS))
    raise SienaError("layer %s: activation %s is not taken; SIENA takes %s" % (name, act, ACTIVATIONS))


def activate(a, c):
    """the activation of layer c on a (numpy), in floating point"""
    np = need("numpy")
    act = c["ativacao"]
    if act == "relu":
        return np.maximum(a, 0)
    if act == "clip":
        return np.clip(a, *c["limites"])
    if act == "leaky_relu":
        return np.where(a < 0, a * c["inclinacao"], a)
    if act in curves.NAMES:
        return curves.floating(act, a)
    assert act in ("linear", "softmax"), "activation " + act
    return a


def unpool(W, pool, kernel=None):
    """the weights W, which read the pooled sequence (`kernel` positions of a Conv1D, or every position for a
    Dense), spread over the sequence before the pooling: each weight over the p positions its activation
    averaged, divided by p"""
    np = need("numpy")
    p, s, C = pool["p"], pool["s"], pool["C"]
    k = pool["Lp"] if kernel is None else kernel
    span = (k - 1) * s + p
    if kernel is None:
        span = pool["L"]                    # a Dense reads every position; those no pooling took, with zero weight
    rows = W.reshape(W.shape[0], k, C)
    spread = np.zeros((W.shape[0], span, C))
    for n in range(k):
        spread[:, n * s:n * s + p, :] += rows[:, n, None, :] / p
    return spread.reshape(W.shape[0], span * C)


def export(config, weights, origin):
    """the network, with the weights in numpy ("W" and "b"), and how many normalizations were folded"""
    np = need("numpy")
    net = {"origem": origin, "entradas": None, "forma_entrada": None, "camadas": []}
    shape = None        # ("flat", N) or ("seq", positions, channels)
    pending = None      # (scale, shift) of a normalization waiting for the next layer
    pool = None         # an average pooling waiting for the next layer: {"p", "s", "L", "Lp", "C"}
    folded = 0
    keras2 = str(config.get("keras_version", "3")).startswith("2")

    def fail(name, text):
        raise SienaError("layer %s: %s" % (name, text))

    def activate_last(name, value):
        """the activation `value` on the last layer; hard_sigmoid also folds its a x + c into it"""
        if pool is not None:
            fail(name, "an activation after a pooling: the pooling goes into the weights of the next layer, and "
                       "the activation would have to come before it")
        if not net["camadas"]:
            fail(name, "an activation before the first Dense or Conv1D")
        d = activation_of(value, name, keras2)
        before = net["camadas"][-1]
        if d["ativacao"] == "linear":
            return
        if before["ativacao"] != "linear":
            fail(name, "a second activation (%s) after %s" % (d["ativacao"], before["ativacao"]))
        a, c = d.pop("afim", (1.0, 0.0))
        before["W"], before["b"] = before["W"] * a, before["b"] * a + c
        before.update(d)

    def bias_of(p, n):
        return p["bias"] if p.get("bias") is not None else np.zeros(n)

    for layer in layers_of(config):
        kind, conf = layer["class_name"], layer["config"]
        name = conf.get("name", kind)
        if kind == "InputLayer":
            dims = (conf.get("batch_shape") or conf.get("batch_input_shape"))[1:]
            if len(dims) not in (1, 2):
                fail(name, "an input with %d dimensions; SIENA takes a vector or a sequence (time, channels)"
                     % len(dims))
            shape = ("flat", dims[0]) if len(dims) == 1 else ("seq", dims[0], dims[1])
            net["entradas"] = int(np.prod(dims))
            net["forma_entrada"] = [int(d) for d in dims]
        elif shape is None:
            fail(name, "the model does not start with its input shape (an InputLayer)")
        elif kind == "Reshape":
            if pool is not None:
                fail(name, "a Reshape after a pooling")
            target = conf["target_shape"]
            if len(target) not in (1, 2) or int(np.prod(target)) != int(np.prod(shape[1:])):
                fail(name, "a Reshape to %s" % (target,))
            if pending is not None and target[-1] != len(pending[0]):
                fail(name, "a Reshape changes the channels of a pending normalization")
            shape = ("flat", target[0]) if len(target) == 1 else ("seq", target[0], target[1])
        elif kind == "Flatten":
            if conf.get("data_format", "channels_last") != "channels_last":
                fail(name, "Flatten with channels first")
            shape = ("flat", int(np.prod(shape[1:])))
        elif kind == "Dense":
            if shape[0] != "flat":
                fail(name, "a Dense over a sequence: a Flatten is missing before it")
            p = weights(name, kind)
            # Keras keeps the kernel as [inputs][outputs]
            if p["kernel"].shape != (shape[1], conf["units"]):
                fail(name, "kernel of shape %s; SIENA needs %d inputs and %d outputs"
                     % (p["kernel"].shape, shape[1], conf["units"]))
            W, b = p["kernel"].T, bias_of(p, conf["units"])
            if pool is not None:
                W, pool = unpool(W, pool), None
            if pending is not None:
                scale, shift = pending
                times = W.shape[1] // len(scale)
                b = b + W @ np.tile(shift, times)
                W = W * np.tile(scale, times)
                pending, folded = None, folded + 1
            net["camadas"].append({"nome": name, "tipo": "densa", "entradas": int(W.shape[1]),
                                   "saidas": int(W.shape[0]), "ativacao": "linear", "W": W, "b": b})
            activate_last(name, conf.get("activation"))
            shape = ("flat", conf["units"])
        elif kind == "Conv1D":
            if shape[0] != "seq":
                fail(name, "a Conv1D over an input without channels: a Reshape to (time, channels) is missing")
            _, positions, channels = shape
            kernel, stride = one(conf["kernel_size"]), one(conf["strides"])
            if one(conf.get("dilation_rate", 1)) != 1:
                fail(name, "a Conv1D with dilation")
            if conf.get("data_format", "channels_last") != "channels_last":
                fail(name, "a Conv1D with channels first")
            if conf.get("groups", 1) != 1:
                fail(name, "a grouped Conv1D")
            p = weights(name, kind)
            if p["kernel"].shape != (kernel, channels, conf["filters"]):
                fail(name, "kernel of shape %s; SIENA needs (%d, %d, %d)"
                     % (p["kernel"].shape, kernel, channels, conf["filters"]))
            # Keras keeps the kernel as [kernel][channels][filters]; the window is position by position
            W = p["kernel"].transpose(2, 0, 1).reshape(conf["filters"], kernel * channels)
            b = bias_of(p, conf["filters"])
            if conf["padding"] == "same":
                if stride != 1 or kernel % 2 != 1:
                    fail(name, 'padding "same" needs stride 1 and an odd kernel')
                pad, out = kernel // 2, positions
            elif conf["padding"] == "valid":
                pad, out = 0, (positions - kernel) // stride + 1
            else:
                fail(name, 'padding "%s"; SIENA takes "valid" and "same"' % conf["padding"])
            if pool is not None:
                # over the sequence before the pooling: a wider kernel, a longer stride, more padding
                if pad and pool["p"] > pool["s"]:
                    fail(name, 'padding "same" after a pooling whose windows overlap (pool size %d, stride %d): '
                               "the padding would take activations of the sequence" % (pool["p"], pool["s"]))
                # `positions` ends where the last pooling window ends: what lies after it is padding to the
                # pooled sequence, and takes no normalization term (the hardware reads zero there too)
                W = unpool(W, pool, kernel)
                kernel, stride, pad, positions = (kernel - 1) * pool["s"] + pool["p"], stride * pool["s"], \
                    pad * pool["s"], (pool["Lp"] - 1) * pool["s"] + pool["p"]
                pool = None
            per_position = False
            if pending is not None:
                scale, shift = pending
                if pad:
                    # only the terms of the window that fall inside the sequence take the shift
                    b_pos = []
                    for q in range(out):
                        inside = np.repeat([0 <= q * stride + n - pad < positions for n in range(kernel)], channels)
                        b_pos.append(b + W[:, inside] @ np.tile(shift, kernel)[inside])
                    b, per_position = np.array(b_pos), True
                else:
                    b = b + W @ np.tile(shift, kernel)
                W = W * np.tile(scale, kernel)
                pending, folded = None, folded + 1
            net["camadas"].append({"nome": name, "tipo": "conv1d", "entradas": kernel * channels,
                                   "saidas": int(conf["filters"]), "posicoes": int(out), "passo": stride * channels,
                                   "ativacao": "linear", "W": W, "b": b})
            if pad:
                net["camadas"][-1]["preenche"] = pad * channels
            if per_position:
                net["camadas"][-1]["vies_por_posicao"] = True
            activate_last(name, conf.get("activation"))
            shape = ("seq", out, conf["filters"])
        elif kind in ("Activation", "ReLU", "LeakyReLU"):
            if pending is not None:
                fail(name, "an activation after a normalization that came after another activation")
            if kind == "Activation":
                value = conf["activation"]
            elif kind == "LeakyReLU":
                slope = conf.get("negative_slope", conf.get("alpha", 0.3))
                value = {"siena": "leaky_relu", "inclinacao": float(slope)} if slope else "relu"
            else:
                top, slope = conf.get("max_value"), conf.get("negative_slope") or 0.0
                if conf.get("threshold"):
                    fail(name, "a ReLU with a threshold")
                if top is not None and slope:
                    fail(name, "a ReLU with both max_value and negative_slope")
                value = ({"siena": "clip", "limites": [0.0, float(top)]} if top is not None else
                         {"siena": "leaky_relu", "inclinacao": float(slope)} if slope else "relu")
            activate_last(name, value)
        elif kind in ("AveragePooling1D", "GlobalAveragePooling1D"):
            if shape[0] != "seq":
                fail(name, "a pooling of a vector: it averages the positions of a sequence")
            if pool is not None:
                fail(name, "two poolings in a row")
            if conf.get("data_format", "channels_last") != "channels_last":
                fail(name, "a pooling with channels first")
            _, positions, channels = shape
            if kind == "AveragePooling1D":
                size = one(conf["pool_size"])
                step = one(conf.get("strides") or size)
                if conf.get("padding", "valid") != "valid":
                    fail(name, 'a pooling with padding "%s"; SIENA takes "valid"' % conf.get("padding"))
                if size > positions:
                    fail(name, "a pooling of %d positions over a sequence of %d" % (size, positions))
                pooled = (positions - size) // step + 1
                shape = ("seq", pooled, channels)
            else:
                size = step = positions
                pooled = 1
                shape = ("seq", 1, channels) if conf.get("keepdims") else ("flat", channels)
            pool = {"p": size, "s": step, "L": positions, "Lp": pooled, "C": channels}
        elif kind == "BatchNormalization":
            if pending is not None:
                fail(name, "two normalizations in a row")
            if not (conf.get("center", True) and conf.get("scale", True)):
                fail(name, "a normalization without center or scale")
            if not net["camadas"]:
                fail(name, "a normalization of the input: fold it into the data, or use siena prepare --normalize")
            p = weights(name, kind)
            scale = p["gamma"] / np.sqrt(p["moving_variance"] + conf["epsilon"])
            shift = p["beta"] - p["moving_mean"] * scale
            if len(scale) != shape[-1]:
                fail(name, "a normalization outside the axis of the channels")
            before = net["camadas"][-1]
            if before["ativacao"] == "linear":
                # y = scale * (W x + b - mean) + beta
                before["W"] = before["W"] * scale[:, None]
                before["b"] = (before["b"] - p["moving_mean"]) * scale + p["beta"]
                folded += 1
            else:
                pending = (scale, shift)
        elif kind == "Dropout":
            pass
        else:
            fail(name, "%s is not supported; SIENA takes %s" % (kind, SUPPORTED))
    if pending is not None:
        raise SienaError("a normalization after the activation of the last layer: there is no layer to fold it into")
    if pool is not None:
        raise SienaError("the network ends in a pooling: it goes into the weights of the next layer, and there is none")
    if not net["camadas"]:
        raise SienaError("the model has no Dense or Conv1D layer")
    return net, folded


def to_json(net):
    """the network as rede.json keeps it (pesos and vies as lists), and one line per layer"""
    np = need("numpy")
    out = {k: v for k, v in net.items() if k != "camadas"}
    out["camadas"], lines = [], []
    for c in net["camadas"]:
        W = c["W"]
        d = {k: v for k, v in c.items() if k not in ("W", "b")}
        d["pesos"], d["vies"] = W.tolist(), c["b"].tolist()
        out["camadas"].append(d)
        lines.append("%-16s %-6s %4d -> %-4d %-8s %6d parameters, %4.1f%% zero weights, largest |weight| %.3f%s"
                     % (c["nome"], "conv1D" if c["tipo"] == "conv1d" else "dense", c["entradas"], c["saidas"],
                        activation_text(c), W.size + np.asarray(c["b"]).size, 100.0 * (W == 0).sum() / W.size,
                        np.abs(W).max(),
                        "" if c["tipo"] == "densa" else "; %d positions, step %d%s%s" % (
                            c["posicoes"], c["passo"],
                            ", %d zero activations on each side" % c["preenche"] if c.get("preenche") else "",
                            ", bias per position" if c.get("vies_por_posicao") else "")))
    return out, lines


def activation_text(c):
    """the activation of a layer, as the lines of to_json show it"""
    if c["ativacao"] == "clip":
        return "clip %g..%g" % tuple(c["limites"])
    if c["ativacao"] == "leaky_relu":
        return "leaky %g" % c["inclinacao"]
    return c["ativacao"]


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def products(net):
    """multiplications per sample"""
    return sum(c.get("posicoes", 1) * c["W"].size for c in net["camadas"])
