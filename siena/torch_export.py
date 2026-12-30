"""Reads a PyTorch model: what siena prepare does with --model MODEL.py:NAME [--weights WEIGHTS.pt].

A PyTorch weights file does not hold the architecture, which is the code of forward. So this module
runs MODEL.py (only use a file of yours; keep the training under `if __name__ == "__main__":`, or it
runs again here), builds NAME (a class or a function called without arguments, a call like MyNet(7),
or a variable that already is the model), loads the state_dict if one is given, puts the model in
inference mode, follows forward with torch.fx and turns each operation into the Keras layer that does
the same. From there on it is keras_export.export(): batch normalization is folded by the same code,
and the network comes out in the same form.

Operations accepted, as a module (nn.ReLU), a function (F.relu, torch.relu) or a tensor method
(x.relu()):
  Linear
  Conv1d              no dilation or groups, zero padding; padding 0 ("valid"), or "same"
                      (kernel // 2 on each side) with stride 1 and an odd kernel
  ReLU                becomes the activation of the layer before
  ReLU6, Hardtanh, Hardsigmoid
                      the same, limiting the value to a range (Hardsigmoid is x / 6 + 0.5 limited to
                      0..1: the x / 6 + 0.5 goes into the weights and bias of the layer)
  LeakyReLU           the same, with a slope that is a power of 2 (0.5, 0.25, 0.125...): the hardware
                      makes it a shift
  Sigmoid, Tanh       the same; the hardware reads them from a small table (curves.py)
  AvgPool1d, AdaptiveAvgPool1d, mean over the positions (x.mean(-1), torch.mean(x, 2))
                      folded into the weights of the next layer (keras_export.py says how); no
                      padding, and AdaptiveAvgPool1d only when its output divides the positions
  Softmax, LogSoftmax only at the end; both become "softmax", which siena prepare leaves out
                      (the largest output is the same)
  BatchNorm1d         folded into a neighbouring layer
  Flatten, Unflatten, view, reshape, flatten, unsqueeze, squeeze, permute,
  transpose           only change the shape (see the order of the activations, below)
  Dropout, Identity, contiguous, float
                      do nothing at inference
Anything else stops with a message, and so does a network that is not a chain of layers (a sum of
branches, a concatenation) and a forward with a branch that depends on the values. A Linear or
Conv1d without bias (bias=False) gets a bias of zero.

The order of the activations. PyTorch keeps a sequence channels first, [channel][position]; the
network SIENA builds reads it position by position, the channels of a position together, which is
the order the hardware goes through it. The reader follows where each activation goes through every
view, flatten and permute, and reorders the weights: the columns of a Linear after a flatten, for
instance. What this asks of the data:
  - When the input of the model is a sequence with more than one channel, the input of the network
    is the sequence the first Conv1d reads, position by position, and not the flattened input
    tensor. The network gets "ordem_entrada": input k of the network is x.reshape(-1)[ordem_entrada[k]].
    siena prepare applies it to the data and writes it for siena_io, which applies it to each sample.
    The same holds for the output of a network that ends in a Conv1d ("ordem_saida").
  - A Conv1d or BatchNorm1d in the middle of the network is only accepted on a sequence that came out
    of another Conv1d. After a Linear, view(N, channels, positions) does not give the right order:
    use view(N, positions, channels).permute(0, 2, 1).

Before the network is used, it is computed in numpy on CHECKS random inputs and compared with the
model itself; if the two differ, it stops, and nothing is written.

It needs torch and numpy. tools/exporta_pytorch.py writes rede.json with this module.
"""
import copy
import importlib.util
import pathlib
import sys

import numpy as np
import torch
import torch.fx
import torch.nn as nn
import torch.nn.functional as F

from . import keras_export
from .paths import SienaError

BATCH = 2           # samples of the batch that forward is followed with
CHECKS = 256        # random inputs of the check against the model
TOLERANCE = 1e-9    # difference accepted in the check, relative to 1 + the largest |output| of the sample
TOLERANCE_32 = 1e-4             # the same, when the model only runs in 32-bit floating point

SHAPE_METHODS = ("view", "reshape", "flatten", "unsqueeze", "squeeze", "permute", "transpose")
SHAPE_FUNCTIONS = (torch.flatten, torch.reshape, torch.unsqueeze, torch.squeeze, torch.permute, torch.transpose)
SHAPE_MODULES = (nn.Flatten, nn.Unflatten)
NOTHING_METHODS = ("contiguous", "float")
NOTHING_MODULES = (nn.Identity, nn.Dropout, nn.Dropout1d, nn.AlphaDropout)
DROPOUT_FUNCTIONS = (F.dropout, F.dropout1d, F.alpha_dropout)
RELU_FUNCTIONS = (F.relu, torch.relu)
# activation functions with their parameters, as F.hardtanh(x, min_val, max_val) takes them
ACTIVATION_FUNCTIONS = {F.relu6: ("relu6", ()), F.hardtanh: ("hardtanh", (("min_val", -1.0), ("max_val", 1.0))),
                        F.hardsigmoid: ("hardsigmoid", ()), F.leaky_relu: ("leaky_relu", (("negative_slope", 0.01),)),
                        torch.sigmoid: ("sigmoid", ()), F.sigmoid: ("sigmoid", ()),
                        torch.tanh: ("tanh", ()), F.tanh: ("tanh", ())}
CURVE_MODULES = {nn.Sigmoid: "sigmoid", nn.Tanh: "tanh"}
POOL_FUNCTIONS = {F.avg_pool1d: "avg_pool", F.adaptive_avg_pool1d: "adaptive", torch.mean: "mean"}
SOFTMAX_FUNCTIONS = {F.softmax: "softmax", torch.softmax: "softmax",
                     F.log_softmax: "log_softmax", torch.log_softmax: "log_softmax"}
ACCEPTED = ("Linear, Conv1d, BatchNorm1d, ReLU, ReLU6, Hardtanh, Hardsigmoid, LeakyReLU (slope a power of 2), "
            "Sigmoid, Tanh, "
            "AvgPool1d, AdaptiveAvgPool1d, mean over the positions, Softmax and LogSoftmax at the end, Dropout, "
            "Flatten and changes of shape")


def open_model(target, weights=None):
    """the model of MODEL.py:NAME, with the weights of WEIGHTS.pt if given, in inference mode"""
    cut = target.find(".py:")
    if cut < 0:
        raise SienaError("a PyTorch model is given as MODEL.py:NAME, the file and the class (or the call that "
                         "builds the network)")
    file, name = pathlib.Path(target[:cut + 3]), target[cut + 4:]
    if not file.exists():
        raise SienaError("%s does not exist" % file)
    sys.path.insert(0, str(file.resolve().parent))      # the file of the model imports its neighbours
    spec = importlib.util.spec_from_file_location("_siena_" + file.stem, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    try:
        model = eval(name, vars(module))
        if not isinstance(model, nn.Module) and callable(model):
            model = model()
    except Exception as e:
        raise SienaError("%s in %s: %s: %s" % (name, file.name, type(e).__name__, e)) from None
    if not isinstance(model, nn.Module):
        raise SienaError("%s in %s is a %s, and not a torch.nn.Module" % (name, file.name, type(model).__name__))
    if weights:
        if not pathlib.Path(weights).exists():
            raise SienaError("%s does not exist" % weights)
        try:
            state = torch.load(weights, map_location="cpu", weights_only=True)
        except Exception as e:
            raise SienaError("%s was not read as a state_dict, the file of torch.save(model.state_dict(), ...); the "
                             "whole model, from torch.save(model, ...), does not do: %s"
                             % (pathlib.Path(weights).name, str(e).split("\n")[0])) from None
        for key in ("state_dict", "model_state_dict"):         # a checkpoint with more things inside
            if isinstance(state, dict) and isinstance(state.get(key), dict):
                state = state[key]
        try:
            model.load_state_dict(state)
        except Exception as e:
            raise SienaError("%s is not the state_dict of %s: %s" % (pathlib.Path(weights).name, name, e)) from None
    return model.cpu().eval()


def canonical(channels, positions):
    """the order of the network in a PyTorch sequence: [channel][position] goes to position * channels + channel"""
    return np.arange(positions * channels).reshape(positions, channels).T


def numpy64(t):
    return t.detach().cpu().numpy().astype(np.float64)


def has_tensor(v):
    if isinstance(v, (tuple, list)):
        return any(has_tensor(i) for i in v)
    return isinstance(v, torch.Tensor)


def describe(node, modules):
    if node.op == "call_module":
        return "%s (%s)" % (node.target, type(modules[node.target]).__name__)
    if node.op == "call_method":
        return "x.%s()" % node.target
    return getattr(node.target, "__name__", str(node.target)) + "()"


def classify(node, modules):
    """what the node is for the reader, and its module if it is one"""
    if node.op == "call_module":
        m = modules[node.target]
        for kind, name in ((nn.Linear, "linear"), (nn.Conv1d, "conv"), (nn.BatchNorm1d, "norm"), (nn.ReLU, "relu"),
                           (nn.Softmax, "softmax"), (nn.LogSoftmax, "log_softmax"), (nn.ReLU6, "act"),
                           (nn.Hardtanh, "act"), (nn.Hardsigmoid, "act"), (nn.LeakyReLU, "act"),
                           (nn.Sigmoid, "act"), (nn.Tanh, "act"),
                           (nn.AvgPool1d, "pool"), (nn.AdaptiveAvgPool1d, "pool")):
            if type(m) is kind:
                return name, m
        return ("shape" if type(m) in SHAPE_MODULES else "nothing" if type(m) in NOTHING_MODULES else None), m
    if node.op == "call_method":
        if node.target in ("relu", "softmax", "log_softmax"):
            return node.target, None
        if node.target in ("sigmoid", "tanh"):
            return "act", None
        if node.target == "mean":
            return "pool", None
        return ("shape" if node.target in SHAPE_METHODS else "nothing" if node.target in NOTHING_METHODS else None), None
    if node.op == "call_function":
        if node.target in SOFTMAX_FUNCTIONS:
            return SOFTMAX_FUNCTIONS[node.target], None
        if node.target in ACTIVATION_FUNCTIONS:
            return "act", None
        if node.target in POOL_FUNCTIONS:
            return "pool", None
        if node.target in DROPOUT_FUNCTIONS:
            if node.kwargs.get("training", True) is not False:
                raise SienaError("%s with training=True: the dropout stays on at inference; pass "
                                 "training=self.training" % describe(node, modules))
            return "nothing", None
        return ("relu" if node.target in RELU_FUNCTIONS else "shape" if node.target in SHAPE_FUNCTIONS else None), None
    return None, None


def argument(node, k, name, default):
    """argument k of a call (counting the tensor as 0), given by position or by name"""
    if len(node.args) > k:
        return node.args[k]
    return node.kwargs.get(name, default)


def activation_spec(node, m, modules):
    """the activation of a module, function or method, as keras_export.activation_of takes it"""
    if type(m) in CURVE_MODULES:
        return {"siena": CURVE_MODULES[type(m)]}
    if m is None and node.op == "call_method":         # x.sigmoid(), x.tanh()
        return {"siena": node.target}
    if m is None and ACTIVATION_FUNCTIONS[node.target][0] in ("sigmoid", "tanh"):
        return {"siena": ACTIVATION_FUNCTIONS[node.target][0]}
    if m is not None:
        kind = {nn.ReLU6: "relu6", nn.Hardtanh: "hardtanh", nn.Hardsigmoid: "hardsigmoid",
                nn.LeakyReLU: "leaky_relu"}[type(m)]
        get = {"min_val": getattr(m, "min_val", None), "max_val": getattr(m, "max_val", None),
               "negative_slope": getattr(m, "negative_slope", None)}.get
    else:
        kind, names = ACTIVATION_FUNCTIONS[node.target]
        values = {n: argument(node, k + 1, n, d) for k, (n, d) in enumerate(names)}
        get = values.get
    if kind == "relu6":
        return {"siena": "clip", "limites": [0.0, 6.0]}
    if kind == "hardtanh":
        return {"siena": "clip", "limites": [float(get("min_val")), float(get("max_val"))]}
    if kind == "hardsigmoid":
        return {"siena": "clip", "limites": [0.0, 1.0], "afim": [1.0 / 6.0, 0.5]}
    slope = float(get("negative_slope"))
    return {"siena": "leaky_relu", "inclinacao": slope} if slope else "relu"


def pool_spec(node, m, modules, positions):
    """("window", size, stride) or ("global", keepdims) of a pooling over the positions of a sequence"""
    what = describe(node, modules)
    if isinstance(m, nn.AvgPool1d) or (m is None and node.op == "call_function" and node.target is F.avg_pool1d):
        if m is not None:
            size, stride, padding = m.kernel_size, m.stride, m.padding
        else:
            size = argument(node, 1, "kernel_size", None)
            stride = argument(node, 2, "stride", None)
            padding = argument(node, 3, "padding", 0)
        one = lambda v: v[0] if isinstance(v, (tuple, list)) else v      # noqa: E731
        size, stride, padding = one(size), one(stride) or one(size), one(padding)
        if padding:
            raise SienaError("%s with padding: SIENA takes a pooling without padding" % what)
        return "window", int(size), int(stride)
    if isinstance(m, nn.AdaptiveAvgPool1d) or (m is None and node.target is F.adaptive_avg_pool1d):
        n = m.output_size if m is not None else argument(node, 1, "output_size", None)
        n = n[0] if isinstance(n, (tuple, list)) else n
        if n == 1:
            return "global", True
        if positions % n:
            raise SienaError("%s to %d positions from %d: the windows would not all have the same size"
                             % (what, n, positions))
        return "window", positions // n, positions // n
    dim = argument(node, 1, "dim", None)
    dims = tuple(dim) if isinstance(dim, (tuple, list)) else (dim,)
    if dims not in ((-1,), (2,)):
        raise SienaError("%s over dimension %s: SIENA takes the mean over the positions of a sequence, the last "
                         "dimension of (batch, channels, positions)" % (what, dim))
    return "global", bool(argument(node, 2, "keepdim", False))


def translate(model, shape):
    """the Keras layers that do what forward does, and their weights in the conventions of Keras

    Returns the list of layers (as in the config.json of Keras), the weight sets of each layer by name,
    the order of the input and of the output (for each index of the network, the index in the flattened
    PyTorch tensor) and the activation at the end ("softmax", "log_softmax" or None).
    """
    try:
        gm = torch.fx.symbolic_trace(model)
    except Exception as e:
        raise SienaError("torch.fx could not follow forward, which has to be a fixed sequence of operations, with no "
                         "branch that depends on the values: %s" % e) from None
    torch.manual_seed(2026)
    x = torch.randn(BATCH, *shape, dtype=next((p.dtype for p in model.parameters()), torch.float32))
    interp = torch.fx.Interpreter(gm, garbage_collect_values=False)
    try:
        with torch.no_grad():
            interp.run(x)
    except Exception as e:
        raise SienaError("the model does not run on a batch of %d samples of shape %s: %s"
                         % (BATCH, "x".join(str(d) for d in shape), str(e).split("\n")[0])) from None
    env, modules = interp.env, dict(gm.named_modules())

    def data(n):
        return isinstance(env.get(n), torch.Tensor)

    nodes = list(gm.graph.nodes)
    last_data = [n for n in nodes if n.op not in ("placeholder", "output") and data(n)][-1:]

    total = int(np.prod(shape))
    layers = [{"class_name": "InputLayer", "config": {"batch_shape": [None, total]}}]
    sets = {}
    form = ("flat", total)          # the shape on the Keras side: ("flat", N) or ("seq", positions, channels)
    # for each activation of the PyTorch tensor (without the batch), its index in the order of the network
    ind = ind_input = np.arange(total).reshape(shape)
    last = None                     # the last layer with weights: {"outputs", "activation"}
    pending = False                 # a normalization waits for the next layer
    final = None
    head = None                     # the node whose value is the current activation

    def emit(kind, **conf):
        layers.append({"class_name": kind, "config": conf})

    def name_of(node):
        return node.target if node.target not in sets else node.name     # the same module called twice

    def set_form(target):
        nonlocal form
        if target == form:
            return
        if target[0] == "flat":
            emit("Flatten", data_format="channels_last")
        else:
            emit("Reshape", target_shape=list(target[1:]))
        form = target

    def sequence(node):
        """checks that the current activation is a sequence in the order of the network; returns channels, positions"""
        nonlocal ind, ind_input
        channels, positions = ind.shape
        right = canonical(channels, positions)
        if not np.array_equal(ind, right):
            if last is not None:
                raise SienaError("%s: the activations it gets are not position by position. Only the output of a "
                                 "Conv1d, or the input of the network, is a sequence for a Conv1d or a BatchNorm1d; "
                                 "after a Linear, use view(N, positions, channels).permute(0, 2, 1)"
                                 % describe(node, modules))
            # still the input of the network: its order in the network becomes the one this node reads
            swap = np.empty(ind.size, dtype=np.int64)
            swap[ind.ravel()] = right.ravel()
            ind_input, ind = swap[ind_input], right
        set_form(("seq", positions, channels))
        return channels, positions

    for node in nodes:
        if node.op == "placeholder":
            if data(node):
                if head is not None:
                    raise SienaError("forward takes more than one tensor")
                head = node
            continue
        if node.op == "output":
            if node.args[0] is not head:
                raise SienaError("forward has to return one tensor, the one of its last operation")
            continue
        if not data(node):
            if has_tensor(env.get(node)):       # an LSTM, a split: they return several tensors
                raise SienaError("%s is not accepted; SIENA reads %s" % (describe(node, modules), ACCEPTED))
            continue                # x.size(0), x.shape: numbers that go into a view
        read = [n for n in node.all_input_nodes if data(n)]
        if node.op == "get_attr":
            raise SienaError("forward uses the tensor %s directly (in an F.linear, in a sum): only the layers that are "
                             "modules, like nn.Linear and nn.Conv1d, are read" % node.target)
        if read != [head]:
            raise SienaError("the network is not a chain of layers: %s reads %s"
                             % (describe(node, modules), " and ".join(n.name for n in read)))
        kind, m = classify(node, modules)
        if kind is None:
            raise SienaError("%s is not accepted; SIENA reads %s" % (describe(node, modules), ACCEPTED))
        if final:
            raise SienaError("%s after the softmax: a softmax is only accepted at the end of the network"
                             % describe(node, modules))

        if kind == "linear":
            if ind.ndim != 1:
                raise SienaError("%s on a sequence of shape %s: a flatten is missing before it"
                                 % (describe(node, modules), "x".join(str(d) for d in ind.shape)))
            set_form(("flat", ind.size))
            name = name_of(node)
            kernel = np.empty((ind.size, m.out_features))       # Keras keeps [inputs][outputs]
            kernel[ind] = numpy64(m.weight).T
            sets[name] = {"kernel": kernel,
                          "bias": numpy64(m.bias) if m.bias is not None else np.zeros(m.out_features)}
            emit("Dense", name=name, units=m.out_features, activation="linear")
            form, ind = ("flat", m.out_features), np.arange(m.out_features)
            last, pending = {"outputs": m.out_features, "activation": "linear"}, False
        elif kind == "conv":
            if ind.ndim != 2:
                raise SienaError("%s on a vector: the channel dimension is missing (x.unsqueeze(1) for one channel)"
                                 % describe(node, modules))
            kernel_size, stride = m.kernel_size[0], m.stride[0]
            if m.dilation[0] != 1 or m.groups != 1 or m.padding_mode != "zeros":
                raise SienaError("%s with dilation, groups, or padding that is not zeros" % describe(node, modules))
            if m.padding in ("valid", (0,)):
                padding = "valid"
            elif m.padding in ("same", (kernel_size // 2,)) and stride == 1 and kernel_size % 2 == 1:
                padding = "same"
            else:
                raise SienaError('%s with padding=%s and stride=%d: only no padding, or "same" (kernel // 2 on each '
                                 "side, stride 1 and an odd kernel)" % (describe(node, modules), m.padding, stride))
            channels, positions = sequence(node)
            name = name_of(node)
            sets[name] = {"kernel": numpy64(m.weight).transpose(2, 1, 0),     # [kernel][channels][filters]
                          "bias": numpy64(m.bias) if m.bias is not None else np.zeros(m.out_channels)}
            emit("Conv1D", name=name, filters=m.out_channels, kernel_size=[kernel_size], strides=[stride],
                 padding=padding, dilation_rate=[1], activation="linear")
            out_positions = env[node].shape[2]
            form, ind = ("seq", out_positions, m.out_channels), canonical(m.out_channels, out_positions)
            last, pending = {"outputs": m.out_channels, "activation": "linear"}, False
        elif kind == "norm":
            if m.running_mean is None:
                raise SienaError("%s without running statistics (track_running_stats=False): at inference it still "
                                 "depends on the batch" % describe(node, modules))
            if last is None:
                raise SienaError("%s before the first layer: a normalization of the input is not folded; apply it to "
                                 "the data" % describe(node, modules))
            n = m.num_features
            p = {"gamma": numpy64(m.weight) if m.weight is not None else np.ones(n),
                 "beta": numpy64(m.bias) if m.bias is not None else np.zeros(n),
                 "moving_mean": numpy64(m.running_mean), "moving_variance": numpy64(m.running_var)}
            if ind.ndim == 2:
                sequence(node)          # per channel, as in Keras
            elif ind.ndim == 1:
                set_form(("flat", ind.size))
                for key, v in p.items():        # per activation: in the order of the network
                    p[key] = np.empty(n)
                    p[key][ind] = v
            else:
                raise SienaError("%s on a tensor of %d dimensions" % (describe(node, modules), ind.ndim + 1))
            if pending:
                raise SienaError("%s: two normalizations in a row after an activation" % describe(node, modules))
            if last["activation"] == "linear":
                if n != last["outputs"]:        # it would go into the layer before, which has no weight per activation
                    raise SienaError("%s normalizes %d values and the layer before has %d outputs, with no activation "
                                     "between the two: there is nowhere to fold it"
                                     % (describe(node, modules), n, last["outputs"]))
            else:
                pending = True
            name = name_of(node)
            sets[name] = p
            emit("BatchNormalization", name=name, epsilon=m.eps, center=True, scale=True)
        elif kind == "act":
            if last is None:
                raise SienaError("%s before the first layer" % describe(node, modules))
            if pending:
                raise SienaError("%s after a normalization that came after another activation: there is nowhere to "
                                 "fold the normalization" % describe(node, modules))
            spec = activation_spec(node, m, modules)
            if spec == "relu":
                if last["activation"] != "relu":
                    emit("Activation", activation="relu")
                    last["activation"] = "relu"
            else:
                emit("Activation", name=name_of(node), activation=spec)
                last["activation"] = spec["siena"]
        elif kind == "pool":
            if ind.ndim != 2:
                raise SienaError("%s on a vector: it averages the positions of a sequence" % describe(node, modules))
            channels, positions = sequence(node)
            spec = pool_spec(node, m, modules, positions)
            if spec[0] == "window":
                emit("AveragePooling1D", pool_size=[spec[1]], strides=[spec[2]], padding="valid",
                     data_format="channels_last")
                out_positions = (positions - spec[1]) // spec[2] + 1
                if env[node].shape[2] != out_positions:
                    raise SienaError("%s gives %d positions, and a pooling without padding %d (ceil_mode?)"
                                     % (describe(node, modules), env[node].shape[2], out_positions))
                form, ind = ("seq", out_positions, channels), canonical(channels, out_positions)
            else:
                emit("GlobalAveragePooling1D", keepdims=spec[1], data_format="channels_last")
                form, ind = (("seq", 1, channels), canonical(channels, 1)) if spec[1] else \
                    (("flat", channels), np.arange(channels))
        elif kind in ("relu", "softmax", "log_softmax"):
            if last is None:
                raise SienaError("%s before the first layer" % describe(node, modules))
            if pending:
                raise SienaError("%s after a normalization that came after another activation: there is nowhere to "
                                 "fold the normalization" % describe(node, modules))
            if kind == "relu":
                if last["activation"] != "relu":            # two ReLUs in a row are one
                    emit("Activation", activation="relu")
                    last["activation"] = "relu"
            else:
                if [node] != last_data or ind.ndim != 1 or last["activation"] != "linear":
                    raise SienaError("%s: a softmax is only accepted as the last operation, on the output of a Linear "
                                     "with no activation" % describe(node, modules))
                emit("Activation", activation="softmax")
                last["activation"], final = "softmax", kind
        elif kind == "shape":
            # the same operation on the indices says where each activation went
            indices = torch.arange(BATCH * ind.size).reshape(BATCH, *ind.shape)

            def value(n):
                return indices if n is head else env[n]

            r = getattr(interp, node.op)(node.target, torch.fx.node.map_arg(node.args, value),
                                         torch.fx.node.map_arg(node.kwargs, value))
            steps = (torch.arange(BATCH) * ind.size).reshape(BATCH, *[1] * (r.dim() - 1))
            if r.shape[0] != BATCH or r[0].numel() != ind.size or not torch.equal(r, r[0] + steps):
                raise SienaError("%s mixes the samples of the batch: the first dimension has to stay the batch"
                                 % describe(node, modules))
            ind = np.asarray(ind.ravel()[r[0].numpy()])
        else:
            if not torch.equal(env[node], env[head]):
                raise SienaError("%s changes the values at inference" % describe(node, modules))
        assert tuple(env[node].shape[1:]) == ind.shape, "the shape followed is not the model's at %s" % node.name
        head = node

    if last is None:
        raise SienaError("the network has no Linear and no Conv1d")
    if pending:
        raise SienaError("a normalization after the activation of the last layer: there is nowhere to fold it")
    return layers, sets, np.argsort(ind_input.ravel()), np.argsort(ind.ravel()), final


def evaluate(net, X, final):
    """the network in 64-bit floating point: X is [samples][inputs], in the order of the network"""
    a = X
    for c in net["camadas"]:
        pad, positions, step = c.get("preenche", 0), c.get("posicoes", 1), c.get("passo", 0)
        read = (positions - 1) * step + c["entradas"] - 2 * pad
        a = np.pad(a[:, :read], ((0, 0), (pad, pad)))
        windows = a[:, np.arange(positions)[:, None] * step + np.arange(c["entradas"])]
        a = (windows @ c["W"].T + c["b"]).reshape(len(X), -1)        # the bias per position fits here too
        if c["ativacao"] == "softmax":
            a = a - a.max(1, keepdims=True)
            a = a - np.log(np.exp(a).sum(1, keepdims=True))
            if final == "softmax":
                a = np.exp(a)
        else:
            a = keras_export.activate(a, c)
    return a


def check(model, net, shape, order_in, order_out, final):
    """compares the network with the model on random inputs; returns the largest difference and |output|"""
    torch.manual_seed(2026)
    # from 0.1 to 1000: the network may expect normalized inputs or raw counts
    scale = torch.logspace(-1, 3, CHECKS, dtype=torch.float64).reshape(-1, *[1] * len(shape))
    x = torch.randn(CHECKS, *shape, dtype=torch.float64) * scale
    with torch.no_grad():
        try:
            y, tolerance = copy.deepcopy(model).double()(x), TOLERANCE
        except Exception:               # a forward that fixes 32-bit floating point
            x = x.float()
            y, x, tolerance = model(x).double(), x.double(), TOLERANCE_32
    y = y.reshape(CHECKS, -1).numpy()[:, order_out]
    d = evaluate(net, x.reshape(CHECKS, -1).numpy()[:, order_in], final)
    if d.shape != y.shape:
        raise SienaError("the network read has %d outputs, and the model %d" % (d.shape[1], y.shape[1]))
    difference = np.abs(d - y)
    if not (difference <= tolerance * (1 + np.abs(y).max(1, keepdims=True))).all():
        raise SienaError("the network read does not compute what the model computes: a difference of up to %.3g in "
                         "outputs up to %.3g, on %d random inputs. This is a bug of SIENA's PyTorch reader, or an "
                         "operation of forward it did not see" % (difference.max(), np.abs(y).max(), CHECKS))
    return difference.max(), np.abs(y).max()


def read(target, weights, shape):
    """the network of MODEL.py:NAME as keras_export.export gives it (the weights in numpy), with the shape of
    a sample and, if they are not the identity, ordem_entrada and ordem_saida; how many normalizations were
    folded; and the check against the model: (largest difference, largest |output|)"""
    model = open_model(target, weights)
    try:
        layers, sets, order_in, order_out, final = translate(model, shape)
        origin = target.replace("\\", "/").rsplit("/", 1)[-1]
        if weights:
            origin += " with " + str(weights).replace("\\", "/").rsplit("/", 1)[-1]
        net, folded = keras_export.export({"config": {"layers": layers}}, lambda name, kind: sets[name], origin)
        checked = check(model, net, shape, order_in, order_out, final)
    except AssertionError as e:
        raise SienaError(str(e) or "the network has a shape keras_export does not take") from None
    net["forma_entrada"] = [int(d) for d in shape]
    for key, order in (("ordem_entrada", order_in), ("ordem_saida", order_out)):
        if not np.array_equal(order, np.arange(len(order))):
            net[key] = [int(k) for k in order]
    return net, folded, checked
