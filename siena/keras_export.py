"""A Keras model read straight from its files, without Keras: the network in floating point (rede.json).

    open_model(MODEL.keras)              Keras 3: one file
    open_model(MODEL.json, WEIGHTS.h5)   Keras 2: the architecture and the weights apart

Needs numpy and h5py (the weights are HDF5). The layers it takes:

  Dense
  Conv1D              channels last, no dilation; padding "valid", or "same" with stride 1 and an
                      odd kernel
  Activation          becomes the activation of the layer before
  BatchNormalization  disappears: folded into the weights and bias of a neighbour (below)
  Reshape, Flatten    only change the shape; the order of the activations stays (position by
                      position, with the channels of a position together)
  Dropout             does nothing at inference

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
"vies_por_posicao" the bias is [posicoes][saidas].
"""
import io
import json
import pathlib
import zipfile

from .paths import SienaError

SUPPORTED = "Dense, Conv1D, BatchNormalization, Activation, Reshape, Flatten, Dropout"


def need(module):
    """numpy or h5py, with a message that says how to get it"""
    try:
        return __import__(module)
    except ImportError:
        raise SienaError("siena prepare needs %s: install it with `pip install numpy h5py` (or install siena "
                         "with `uv tool install --editable \".[prepare]\"`)" % module) from None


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


def weights_keras3(h5, name, kind):
    np = need("numpy")
    try:
        group = h5["layers/%s/vars" % name]
    except KeyError:
        raise SienaError("the model file has no weights for layer %s" % name) from None
    names = KERAS3_ORDER[kind]
    if len(group) != len(names):
        raise SienaError("layer %s: expected %d variables (%s), the file has %d"
                         % (name, len(names), ", ".join(names), len(group)))
    return {n: group[str(i)][()].astype(np.float64) for i, n in enumerate(names)}


def open_model(model, weights=None):
    """the model's configuration, a function weights(name, kind) and where it came from"""
    h5py = need("h5py")
    model = pathlib.Path(model)
    if not model.exists():
        raise SienaError("%s does not exist" % model)
    if weights is None:
        if model.suffix != ".keras":
            raise SienaError("%s: give a Keras 3 file (.keras), or a Keras 2 architecture (.json) with its weights "
                             "(--weights WEIGHTS.h5)" % model.name)
        try:
            z = zipfile.ZipFile(model)
            config = json.loads(z.read("config.json"))
            h5 = h5py.File(io.BytesIO(z.read("model.weights.h5")), "r")
        except (zipfile.BadZipFile, KeyError) as e:
            raise SienaError("%s is not a Keras 3 file: %s" % (model.name, e)) from None
        return config, lambda name, kind: weights_keras3(h5, name, kind), model.name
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


def export(config, weights, origin):
    """the network, with the weights in numpy ("W" and "b"), and how many normalizations were folded"""
    np = need("numpy")
    net = {"origem": origin, "entradas": None, "forma_entrada": None, "camadas": []}
    shape = None        # ("flat", N) or ("seq", positions, channels)
    pending = None      # (scale, shift) of a normalization waiting for the next layer
    folded = 0

    def fail(name, text):
        raise SienaError("layer %s: %s" % (name, text))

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
            if p["kernel"].shape != (shape[1], conf["units"]) or p.get("bias") is None:
                fail(name, "kernel of shape %s and %s; SIENA needs a Dense with bias, %d inputs and %d outputs"
                     % (p["kernel"].shape, "a bias" if p.get("bias") is not None else "no bias", shape[1], conf["units"]))
            W, b = p["kernel"].T, p["bias"]
            if pending is not None:
                scale, shift = pending
                times = W.shape[1] // len(scale)
                b = b + W @ np.tile(shift, times)
                W = W * np.tile(scale, times)
                pending, folded = None, folded + 1
            net["camadas"].append({"nome": name, "tipo": "densa", "entradas": int(W.shape[1]),
                                   "saidas": int(W.shape[0]), "ativacao": conf.get("activation", "linear"),
                                   "W": W, "b": b})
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
            if p["kernel"].shape != (kernel, channels, conf["filters"]) or p.get("bias") is None:
                fail(name, "kernel of shape %s; SIENA needs a Conv1D with bias" % (p["kernel"].shape,))
            # Keras keeps the kernel as [kernel][channels][filters]; the window is position by position
            W = p["kernel"].transpose(2, 0, 1).reshape(conf["filters"], kernel * channels)
            b = p["bias"]
            if conf["padding"] == "same":
                if stride != 1 or kernel % 2 != 1:
                    fail(name, 'padding "same" needs stride 1 and an odd kernel')
                pad, out = kernel // 2, positions
            elif conf["padding"] == "valid":
                pad, out = 0, (positions - kernel) // stride + 1
            else:
                fail(name, 'padding "%s"; SIENA takes "valid" and "same"' % conf["padding"])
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
                                   "ativacao": conf.get("activation", "linear"), "W": W, "b": b})
            if pad:
                net["camadas"][-1]["preenche"] = pad * channels
            if per_position:
                net["camadas"][-1]["vies_por_posicao"] = True
            shape = ("seq", out, conf["filters"])
        elif kind == "Activation":
            if pending is not None:
                fail(name, "an activation after a normalization that came after another activation")
            if not net["camadas"]:
                fail(name, "an activation before the first Dense or Conv1D")
            net["camadas"][-1]["ativacao"] = conf["activation"]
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
                        c["ativacao"], W.size + np.asarray(c["b"]).size, 100.0 * (W == 0).sum() / W.size,
                        np.abs(W).max(),
                        "" if c["tipo"] == "densa" else "; %d positions, step %d%s%s" % (
                            c["posicoes"], c["passo"],
                            ", %d zero activations on each side" % c["preenche"] if c.get("preenche") else "",
                            ", bias per position" if c.get("vies_por_posicao") else "")))
    return out, lines


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def products(net):
    """multiplications per sample"""
    return sum(c.get("posicoes", 1) * c["W"].size for c in net["camadas"])
