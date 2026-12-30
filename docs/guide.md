# SIENA user guide

SIENA takes a trained neural network and gives you Verilog for an FPGA,
checked bit for bit against a model of the same network in fixed point, with
an area estimate and a description of how to connect it. This guide goes
from installing it to connecting the accelerator to the rest of your design.

- [The workflow](#the-workflow)
- [1. Install](#1-install)
- [2. The first ten minutes](#2-the-first-ten-minutes)
- [3. Bring your own network](#3-bring-your-own-network)
- [4. Configure the target](#4-configure-the-target)
- [5. Generate, test, measure](#5-generate-test-measure)
- [6. Read the results and connect the accelerator](#6-read-the-results-and-connect-the-accelerator)
- [7. Which architecture, and how large](#7-which-architecture-and-how-large)
- [8. When something goes wrong](#8-when-something-goes-wrong)
- [9. What SIENA does not do yet](#9-what-siena-does-not-do-yet)
- [Reference: siena.toml](#reference-sienatoml)

## The workflow

```
 trained Keras or PyTorch model and samples of its input               you
        |
        |  1. prepare   siena prepare NET --model M --data D   ->  NET/rede_fixa.json  (fixed point, test samples)
        |                                                          NET/siena.toml      (an NPU, every key commented)
        |  2. choose    siena explore NET                      ->  a table of area and cycles   (optional)
        |               siena init NET --pick N                ->  NET/siena.toml      (the target you chose)
        |  3. build     siena run NET                          ->  NET/build/NAME/     (Verilog, test, area)
        |  4. connect   NET/build/NAME/report.md               ->  ports, numbers, one sample cycle by cycle,
        |                                                          siena_io.py and siena_io.h
        v
 an accelerator you know how to use
```

`siena run` is three steps that can also run one at a time: `generate`
writes the Verilog and its testbench, `test` simulates it bit for bit
against the reference model, `measure` synthesizes it with Yosys. Step 2
is optional.

`siena start` runs steps 1 to 3 on one screen and asks what it cannot find
alone: put the model and samples of its input in a folder and run it there
([section 2](#all-of-it-on-one-screen-siena-start)).

## 1. Install

**The installer** does it all in one line, from the main branch of the
repository (no release needed). On Linux and macOS:

```sh
curl -fsSL https://raw.githubusercontent.com/ART3121/siena/main/install.sh | sh
```

On Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/ART3121/siena/main/install.ps1 | iex
```

It installs uv if it is missing, then the `siena` command with numpy and
h5py, and then checks the simulators. If SIENA does not find Icarus Verilog
and Yosys, it offers to install, at your choice:

- **AURORA**, with YANC, Icarus Verilog, Verilator and Yosys and without the
  IDE, through AURORA's own installer (Linux x64, macOS on Apple Silicon,
  Windows). An AURORA already installed only gets the ones it lacks;
- **the OSS CAD Suite** (Icarus Verilog, Verilator, Yosys), about 650 MB to
  download and 2.2 GB unpacked, into `~/.local/share/siena/oss-cad-suite`,
  where SIENA looks (Linux and macOS only; checked against the SHA-256 GitHub
  lists for the file);
- nothing, to install them yourself.

It ends with what `siena tools` finds. In a terminal it draws a screen in the
look of `siena start`: each step with a spinner and its time, a bar for the
download, the choice with the arrow keys; what uv and the tool installers
print goes to a log, shown only if a step fails. Out of a terminal, or with
`--plain` (`$env:SIENA_PLAIN = "1"` on Windows), it prints plain lines with
all of that output. Running it again updates siena; a siena installed from a
clone (below) is left as it is. Without questions, for a lab or a script:
`... | sh -s -- --yes --tools aurora` (or `oss-cad-suite`, `none`),
`--pytorch` for torch too; on Windows, `$env:SIENA_TOOLS = "aurora"` and
`$env:SIENA_PYTORCH = "1"` before the line. The comment at the top of
[`install.sh`](../install.sh) and [`install.ps1`](../install.ps1) lists every
option.

**By hand.** The dependencies, and which steps need each one:

| Dependency | Used by | Needed |
|---|---|---|
| Python 3.11 to 3.14 | the `siena` command | always; uv picks one, and downloads it if the machine has none |
| [uv](https://docs.astral.sh/uv/), or pip | installing the command | always; on Windows plain Python and pip are enough (below) |
| Icarus Verilog (`iverilog`, `vvp`) | `siena test`, `siena run` | to simulate |
| Yosys (`yosys`, `yosys-abc`) | `siena measure`, `siena run`, `siena explore` | to count the area |
| Verilator 5, with a C++ compiler (g++ or clang), `make` and Perl | the test of a stream dataflow and of an NPU on a SAPHO processor, some ten times faster | no: without Verilator, Icarus runs those tests too |
| [YANC](https://github.com/nipscernlab/yanc) | an NPU on a SAPHO processor (`host = "sapho"`): it compiles the C± program | only for that target |
| numpy and h5py | `siena prepare` and `siena start`: a Keras model is read without Keras | always; they are installed with the command |
| torch | `siena prepare` with a PyTorch model | only for PyTorch: run in the environment where the model was trained, or install with `[pytorch]` |

Icarus Verilog, Yosys and Verilator come together in the
[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build/releases);
separate installs of the three work as well. The C++ compiler, `make` and
Perl that Verilator calls are not in the OSS CAD Suite: on Linux they come
from the distribution (`build-essential` and `perl` on Debian and Ubuntu,
`gcc-c++`, `make` and `perl` on Fedora), on macOS from the Xcode command line
tools, and on Windows the AURORA bundle carries them (below). Verilator does
not work without them, and SIENA uses it whenever it finds it, so install
them with it.

SIENA is used here with Python 3.12 and 3.14, Icarus Verilog 14.0 (devel),
Verilator 5.053 and Yosys 0.70, on Linux. The area changes with the version
of Yosys: `jet_linear` measures 808 LUTs with Yosys 0.70 (the AURORA bundle)
and 708 with Yosys 0.72 (the OSS CAD Suite of 2026-12-19). Compare areas
measured with the same version.

```sh
git clone https://github.com/ART3121/siena
cd siena
uv tool install --editable .              # puts `siena` in ~/.local/bin, with numpy and h5py
siena --version
```

If `siena` is not found, `~/.local/bin` is not on your PATH: run
`uv tool update-shell` and open a new terminal. For a PyTorch model add
torch: `uv tool install --editable ".[pytorch]"`.

SIENA takes Python 3.11 to 3.14 for now, because h5py has no ready package
for 3.15 yet (h5py 3.16.0, December 2026). uv takes care of it: on a machine
with only 3.15 it downloads a 3.14 for the command, and the rest of the
machine keeps its Python.

**On Windows, with Python and pip** (Python 3.11 to 3.14, from python.org
or the Microsoft Store):

```powershell
git clone https://github.com/ART3121/siena
cd siena
python -m pip install --editable .
python -m siena --version
```

`python -m siena` is the `siena` command: every `siena ...` line of this
guide works as `python -m siena ...`, in any folder. The `siena` command
itself also works once Python's `Scripts` folder is on the PATH (pip names
the folder in a warning when it is not). From the root of the clone,
`python -m siena` works even without installing.

Then check that SIENA finds the tools:

```sh
siena tools
```

```
iverilog   /opt/oss-cad-suite/bin/iverilog
vvp        /opt/oss-cad-suite/bin/vvp
verilator  /opt/oss-cad-suite/bin/verilator
yosys      /opt/oss-cad-suite/bin/yosys
yosys-abc  /opt/oss-cad-suite/bin/yosys-abc
YANC       /opt/yanc
aurora     not installed (optional)
```

SIENA looks for each tool first in `SIENA_OSS_CAD` (a folder with `bin/`
inside, such as the OSS CAD Suite's) and `SIENA_YANC` (the YANC folder, the
one with `bin/` and `SAPHO/`), then on the PATH, then in the OSS CAD Suite of
the installer, then in the AURORA bundle. A tool marked `missing` is needed
only by the step that uses it; `siena tools --check` exits with 1 when
Icarus Verilog or Yosys is missing.

**AURORA is optional.** If it is installed, SIENA also finds the tools in its
bundle, so nothing else is needed: on Windows, installing AURORA is the
simplest way to get Icarus, Verilator, Yosys and YANC. `siena generate
--aurora` writes the output as an AURORA project as well, to open it in the
IDE.

**On Windows** the AURORA bundle keeps only Yosys in `oss-cad-suite\bin`;
Icarus Verilog and Verilator come from MSYS2, in `msys\ucrt64\bin`. SIENA
looks in both. Verilator there is `verilator_bin.exe`, and SIENA runs it with
the compiler, the `make` and the Python of the same tree, so nothing has to
be on the PATH. `SIENA_OSS_CAD` can also point at an MSYS2 prefix of your
own, the folder that has `bin\iverilog.exe`.

With `--editable`, a `git pull` updates the command too. Without a clone
(no example networks then, only your own), as the installer does:
`uv tool install --python ">=3.11,<3.15"
https://github.com/ART3121/siena/archive/main.tar.gz`. The `--python` is
needed here: from an address uv chooses the Python before it reads the
limit of the package. Run the same line with `--reinstall --refresh` to
update.

## 2. The first ten minutes

**A network that is already here.** Every folder in `networks/` has a
network in fixed point (`rede_fixa.json`) and a `siena.toml`. From the root
of the clone:

```sh
siena run networks/jet_linear
```

```
generated  jet_linear: dataflow, handshake input: 5 multipliers (5), predicted latency 19 cycles, one sample every 20
test       PASS: 100 samples, latency 19 cycles, one every 20 cycles (Icarus Verilog)
measure    808 LUTs, 338 registers, 5 multipliers, 2 M10K, 0 MLAB (Yosys, Cyclone V)
report     networks/jet_linear/build/jet_linear/report.md
connect    networks/jet_linear/build/jet_linear/report.md, section "How to connect"; siena_io.py and siena_io.h convert the numbers
```

- `generated`: what was written, and the latency the generator predicts.
- `test`: the accelerator was simulated with the network's 100 test samples and
  every output bit matched the reference model. Latency is from the input
  accepted to the output valid; "one every" is how often it takes a new input.
- `measure`: the area that Yosys estimates for a Cyclone V.
- The output is in `build/` next to the network: `networks/jet_linear/build/jet_linear/`.

**How to connect it.** `report.md` ends with a section "How to connect": the
top module and the files to add to your project, a table of the ports, what
the numbers on them mean, one sample cycle by cycle, and the instance to
paste. Next to it, `siena_io.py` (and `siena_io.h`, for C) turns real values
into the integers of the ports and back. For `jet_linear`, whose input port
`x` carries the 16 inputs side by side and whose output `y` the 5 scores:

```python
import siena_io                               # from networks/jet_linear/build/jet_linear
x = siena_io.pack(siena_io.to_hardware(features), siena_io.INPUT_PORT_BITS)   # 16 reals -> the value for port x
scores = siena_io.from_hardware(siena_io.unpack(y, siena_io.OUTPUTS, siena_io.OUTPUT_PORT_BITS))  # port y -> 5 reals
siena_io.predicted_class(scores)              # "g", "q", "w", "z" or "t"
```

`python siena_io.py check`, in that folder, converts the test samples to
real values and back, and checks that nothing changes.

**The other sizes.** One network gives many accelerators: an NPU of 1, 2, 4...
MACs, or a dataflow with more or fewer multipliers.

```sh
siena explore networks/jet_linear
```

```
| #  | target       | keys                                     | LUTs | registers | multipliers | M10K | MLAB | cycles per sample |   |
|----|--------------|------------------------------------------|------|-----------|-------------|------|------|-------------------|---|
| 1  | npu_m1       | macs = 1                                 | 228  | 125       | 1           | 1    | 10   | 100 (predicted)   | * |
| 2  | npu_m2       | macs = 2                                 | 386  | 181       | 2           | 1    | 20   | 68 (predicted)    | * |
| 3  | npu_m4       | macs = 4                                 | 680  | 286       | 4           | 2    | 40   | 52 (predicted)    |   |
...
| 8  | handshake_4  | input = "handshake", multipliers = 4     | 443  | 285       | 4           | 2    | 0    | 24 (predicted)    | * |
| 9  | handshake_16 | input = "handshake", multipliers = 16    | 803  | 591       | 16          | 0    | 0    | 9 (predicted)     | * |
| 10 | handshake_64 | input = "handshake", multipliers = 64    | 2276 | 655       | 40          | 0    | 0    | 6 (predicted)     | * |
```

The ones marked `*` are the choices worth making: every other target is
larger in some resource or slower. `siena init networks/jet_linear
--pick 9 --file fast.toml` writes that target as `fast.toml`, and `siena run
networks/jet_linear/fast.toml` builds it. Section 4 says more.

**Your own model.** `siena prepare` takes a trained Keras or PyTorch model and samples
of its input, chooses the bits, and writes the network in fixed point and a
`siena.toml`. With the reference CNN of this repository and synthetic
pulses as the samples:

```sh
python tools/pulsos_tile.py pulsos.npy        # 20020 windows of 7 ADC samples (needs numpy)
siena prepare my_cnn --model networks/tile_cnn/modelo_cnn.keras --data pulsos.npy
siena run my_cnn
```

```
model      modelo_cnn.keras: 5 layers, 11185 parameters, 21120 multiplications per sample, 2 batch normalizations folded
...
fraction   the fraction bits tried against the network in floating point, on 2000 samples (the cheapest within the tolerance):
              FW        FA  weight bits  activation bits  memory (kbit)  error
              10         8           16               20          184.1  2.318% of the outputs' spread, over the tolerance
           -> 12         2           18               14          203.3  0.339% of the outputs' spread
...
fixed      FW = 12, FA = 2; on 20000 samples, against the network in floating point: 0.345% of the outputs' spread
written    my_cnn/rede.json and my_cnn/rede_fixa.json: 102 test samples (2 corners, 100 of the data), the same in numpy and in the reference model
written    my_cnn/siena.toml: an NPU with the defaults, every key commented
next       siena run my_cnn
```

That is the whole path: a model and data in, a checked accelerator out, with
the description of how to connect it. Section 3 explains `siena prepare`.
A network of your own can live in any folder; `my_cnn/` and `pulsos.npy` are
only the example, and git lists them as new files until you delete them.

### All of it on one screen: siena start

`siena start` runs the same path and asks along the way. Put the trained
model and samples of its input in a folder, and run it there or give the
folder:

```sh
mkdir my_cnn && cp networks/tile_cnn/modelo_cnn.keras pulsos.npy my_cnn/
siena start my_cnn
```

It finds the model (a `.keras`; a `.h5` saved whole; a Keras 2 `.json` with
its `.h5` next to it; or a `.py` with a class of `torch.nn.Module`, with its
`.pt`) and the samples
(`.npy`, `.npz` or `.csv`, in the folder or next to the model). It asks only
what it cannot tell: which file, when there are several; where they are,
when there are none (Tab completes the path); and which FPGA. Then it runs
`prepare` and `explore` and asks what matters most: the smallest
accelerator, the fastest or the balanced one, each shown with its area, its
cycles per sample and what it is in plain words; or "See all": the targets
marked `*`, from the slowest to the fastest, and after them, faint, those
another target beats in everything, each with the one that beats it, so
that they can still be compared or built (a `compress_weights` NPU on a
network whose weights fit in one memory block anyway, for one). Enter takes
the balanced one.
It writes the `siena.toml` of the target chosen, removes the folders of the
explored targets (as `siena init --pick` does; the table stays) and runs
`generate`, `test` and `measure`. The screen shows each step with its
progress and ends with where the Verilog is and how to connect it;
everything the steps said is in `build/start.log`.

The screen at the choice, for the jet tagger of `networks/jet_tagger` (the
line with the name of SIENA, above it, is left out here):

```
  ✓ model  ✓ prepare  ✓ explore  ⠋ choose  · generate  · test  · measure

  ── question ─────────────────────────────────────────────────────────
  What matters most for this accelerator?
  LUTs by Yosys; cycles per sample predicted by the generator.

    smallest    NPU, compressed, 1 bit/cycle    479 LUTs  41746 cycles
  › balanced    Dataflow, 16 multipliers       3869 LUTs    356 cycles
    fastest     Dataflow, 256 multipliers     23777 LUTs     24 cycles
    see all 13  12 worth choosing, 1 beaten in everything

    Dataflow, 16 multipliers
    3869 LUTs, 16 multipliers, 12 memory blocks (M10K); 356 cycles per sample
    One block of hardware per layer, in an assembly line: a new sample goes
    in before the last one comes out. The weights are fixed in the hardware.
```

"see all" is the table of `siena explore` on the screen: one row a target,
with its LUTs, multipliers, memory and cycles, the slowest first; the three
suggested in colour; and, under a line, those another target beats in
everything, faint. While the choice is open, the steps go on one line, to
leave the room to the table.

The arrows (or `j` and `k`) move, a digit jumps to that option, Enter
accepts, Tab completes a path, and Ctrl+C stops at any step, the terminal
as it was. A PyTorch model is read by running it, so `siena start` has to
run where torch is: install siena with torch (`install.sh --pytorch`), or in
the environment of the training (from the clone, `uv pip install --python
ENV/bin/python -e .`) and run `ENV/bin/siena start`. A `.py` that seems to
train at its top level, out of `if __name__ == "__main__":`, is not run
before `siena start` asks; out of a terminal it stops there.

The first time `siena start` runs in a terminal, and whenever the folder has
no model nor `rede_fixa.json`, it shows first what the folder needs: the
files of a model, the samples, and the layers taken
([your first network](#your-first-network)). `--guide` shows it again.

A folder that already has `rede_fixa.json` keeps it, unless you choose to
prepare it again, and an exploration that still holds for the network and
the FPGA is used again. `siena start` prepares with the defaults of `siena
prepare`: for `--tolerance`, `--normalize`, `--word` or `--classes`, run
`siena prepare` first and then `siena start`, which keeps that network. When
`siena.toml` was changed by hand, the target goes to `start.toml`, next to
it.

How the three are found: each marked target has a place in the range of
area (LUTs, multipliers and memory blocks, each by ratio to the least) and
in the range of cycles per sample. The smallest has the least area, the
fastest the fewest cycles, and the balanced one the best of its two places
at worst: the middle of the table rather than one of its ends. `--prefer
smallest` or `--prefer fastest` puts Enter on another of the three, and out
of a terminal builds it.

Every answer can come from an option: `--model`, `--weights`, `--data`,
`--fpga`, `--prefer`, `--fresh` to explore again, and `--guide`. With `--plain`, or when
the output is not a terminal, nothing is asked: the answers come from the
options or the defaults, and a question with no default stops with the
option that answers it. `--json` writes one JSON object per line (`step`,
`say`, `progress` and, last, `end`), for a program that shows the progress
its own way.

## 3. Bring your own network

### Your first network

The shortest way in: a folder with the trained model and a few hundred
samples of its input, and `siena start` in it. The first time it runs, and
whenever the folder has no model, `siena start` shows first what the folder
needs; `siena start --guide` shows it again.

For Keras:

```
my_net/
  model.keras      model.save("model.keras"), after the training
  samples.npy      np.save("samples.npy", X_test[:500])
```

The single file of `model.save("model.h5")` works too, and so does the pair
of `model.to_json()` and `model.save_weights("weights.h5")`.

For PyTorch:

```
my_net/
  model.py         the class of the network; the training under if __name__ == "__main__":
  weights.pt       torch.save(model.state_dict(), "weights.pt")
  samples.npy      np.save("samples.npy", X_test[:500])
```

with a `model.py` like this one:

```python
import numpy as np
import torch
import torch.nn as nn


class MyNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.hidden = nn.Linear(16, 32)
        self.out = nn.Linear(32, 5)

    def forward(self, x):
        return self.out(torch.relu(self.hidden(x)))


if __name__ == "__main__":
    model = MyNet()
    ...                                    # read the data and train
    torch.save(model.state_dict(), "weights.pt")
    np.save("samples.npy", X_test[:500])
```

Then `siena start` in the folder. A PyTorch model needs siena installed with
torch: `install.sh --pytorch` ([section 1](#1-install)).

What gets in the way most often:

| What | Why, and what to do |
|---|---|
| the network is in a notebook (`.ipynb`) | siena does not read notebooks. Keras: `model.save("model.keras")` in the notebook. PyTorch: copy the class into a `.py`, and save the weights and the samples from the notebook |
| the training runs when the `.py` runs | siena runs the file to build the class, so the training would run again, and its data are seldom where siena runs it: put it under `if __name__ == "__main__":`. `siena start` asks before running such a file, and `siena prepare` warns |
| `torch.save(model, "x.pt")`, the whole object | save the `state_dict`: `torch.save(model.state_dict(), "weights.pt")`. A checkpoint, a dict with the `state_dict` under `model_state_dict` or `state_dict`, is read as it is |
| the class takes arguments, `MyNet(16, 32, 5)` | `siena start` asks how to build it: type the call, `MyNet(16, 32, 5)` |
| LSTM, GRU, Conv2D, a sum of branches, GELU, SiLU, ELU | not taken yet ([what SIENA accepts](#what-siena-accepts)); sigmoid and tanh are, and so are hard sigmoid and hard tanh, which cost less |

**A network written with an AI assistant.** Paste this into the request,
before the network is written:

> Write the network in PyTorch: the class in a .py file, deriving from
> nn.Module and built without arguments, and the training under
> `if __name__ == "__main__":`. At the end of the training, save the weights
> with `torch.save(model.state_dict(), "weights.pt")` and about 500 test
> inputs with `np.save("samples.npy", X_test[:500])`. Use only nn.Linear,
> nn.Conv1d (no dilation or groups; padding 0, or "same" with stride 1 and an
> odd kernel), nn.BatchNorm1d, nn.ReLU (or nn.ReLU6, nn.Hardtanh,
> nn.Hardsigmoid, nn.LeakyReLU with a slope of 0.5, 0.25, 0.125...,
> nn.Sigmoid, nn.Tanh), nn.AvgPool1d, nn.Flatten and nn.Dropout, and a
> softmax only at the output. No LSTM, GRU, Conv2d, GELU or SiLU, and
> forward is a chain of layers, with no sum of branches and no
> concatenation.

### What SIENA accepts

A Keras model (Keras 3: one `.keras` file; Keras 2: `model.json` and
`weights.h5`, or the single `.h5` of `model.save("model.h5")`) made of these
layers:

| Layer | Notes |
|---|---|
| `Dense` | with or without bias |
| `Conv1D` | channels last, no dilation; padding `valid`, or `same` with stride 1 and an odd kernel; with or without bias |
| `Activation` | as a layer or as the `activation` of a Dense or Conv1D: `relu`, `linear`, `relu6`, `hard_tanh`, `hard_sigmoid`, `sigmoid`, `tanh` (see the activations below). A softmax on the last layer is left out, since it does not change which output is largest. Any other activation (gelu, silu, elu...) stops `siena prepare` with a message |
| `ReLU`, `LeakyReLU` | `ReLU` with or without `max_value`; a leaky ReLU (`LeakyReLU`, or `ReLU` with `negative_slope`) only with a slope that is a power of 2: 0.5, 0.25, 0.125... |
| `AveragePooling1D`, `GlobalAveragePooling1D` | padding `valid`; folded into the weights of the next layer |
| `BatchNormalization` | folded into the weights of a neighbouring layer |
| `Reshape`, `Flatten` | only change the shape |
| `Dropout` | removed: it does nothing at inference |

Or a PyTorch model: an `nn.Module` whose `forward` is a chain of these
operations, written as modules (`nn.ReLU`), functions (`F.relu`,
`torch.relu`) or tensor methods (`x.relu()`):

| Operation | Notes |
|---|---|
| `nn.Linear` | |
| `nn.Conv1d` | no dilation, no groups, zero padding; `padding=0`, or `"same"` (kernel // 2 on each side) with stride 1 and an odd kernel |
| ReLU | becomes the activation of the layer before |
| `nn.ReLU6`, `nn.Hardtanh`, `nn.Hardsigmoid` | the same, limiting the value to a range (`Hardtanh` with any `min_val` and `max_val`) |
| `nn.LeakyReLU` | the same, only with a slope that is a power of 2 (the default, 0.01, is not: train with 0.0078125 or 0.125, say) |
| `nn.Sigmoid`, `nn.Tanh` | the same; also `torch.sigmoid`, `torch.tanh`, `F.sigmoid`, `F.tanh`, `x.sigmoid()`, `x.tanh()` |
| Softmax, LogSoftmax | only as the last operation, and left out as in Keras. Any other activation stops `siena prepare` with a message |
| `nn.AvgPool1d`, `nn.AdaptiveAvgPool1d`, `x.mean(-1)` | no padding; folded into the weights of the next layer. `AdaptiveAvgPool1d(n)` when n divides the positions; the mean only over the positions (the last dimension) |
| `nn.BatchNorm1d` | folded into the weights of a neighbouring layer |
| `Flatten`, `Unflatten`, `view`, `reshape`, `flatten`, `unsqueeze`, `squeeze`, `permute`, `transpose` | only change the shape |
| `Dropout`, `Identity` | removed |

A sum of branches, a concatenation, or a `forward` with a branch that
depends on the values stops `siena prepare`: the network has to be a chain.

**The activations past ReLU.** ReLU6, hard tanh and hard sigmoid limit the
value to a range: in the hardware, two comparisons after the saturation.
Hard sigmoid is that range, 0 to 1, after x / 6 + 0.5 (0.2 x + 0.5 in Keras
2), and the x / 6 + 0.5 goes into the weights and bias of its layer. A leaky
ReLU shifts the negative values right, so its slope has to be a power of 2;
a network trained with another slope stops `siena prepare` with the nearest
power of 2 to train with. In the NPU they are a block after the
requantization (`hardware/modules/npu/npu_act.v`), generated only when a
layer uses them, with the ranges of the network in a table fixed at
synthesis; with 1 MAC it took 41 to 113 LUTs more than the same NPU with ReLU
in their place (Yosys, Cyclone V, three test networks). In the dataflow
architectures every layer has its own requantization
(`hardware/modules/common/requant.v`), and the shift and the range are
constants of the layer: against the same networks with ReLU, handshake and
stream, they took 1 to 699 LUTs fewer, not more.

**Sigmoid and tanh** are curves, and the hardware reads them from a table
(`siena/curves.py`, `hardware/modules/common/curve.v`). The table is small
whatever the width of the activations: the curve is symmetric about a point
(sigmoid(-x) = 1 - sigmoid(x), tanh(-x) = -tanh(x)), so it holds x >= 0
only; past 8 for the sigmoid and 4 for tanh the value is 1; and the input
loses its low bits first, down to a step of 2^-5 for the sigmoid and 2^-7
for tanh. That is at most 256 entries for the sigmoid and 512 for tanh, and
an error of at most 2^-8 = 0.0039 against the true curve, plus the rounding
of the output to FA bits. The error `siena prepare` prints, against the
network in floating point, counts it. The cost, in Yosys for Cyclone V, on
three test networks with both curves, against the same networks with ReLU
in their place: 150 to 266 LUTs more in an NPU with 1 MAC, 602 to 1067 with
4 MACs, and 140 to 264 in the handshake dataflow. Each lane of the NPU and
each MAC of a dataflow layer has its own copy of the table, so the cost
grows with the MACs. A loadable NPU holds one table per function and FA of
its family. Hard sigmoid and hard tanh cost two comparisons: when the
network can be trained with them, they are cheaper. A sigmoid at the end of
a classification of two classes changes nothing in which class wins; trained
without it (`BCEWithLogitsLoss` in PyTorch, `from_logits=True` in Keras),
the network gives the logit, and the hardware has no table. Other curves
(GELU, SiLU, ELU, softplus) are not taken yet.

**Average pooling** costs nothing in the hardware: it is a sum of
activations divided by the pool size, after the activation of the layer
before, and it goes into the weights of the next layer. A Conv1D of kernel k
and stride t after a pooling of size p and stride s becomes one of kernel
(k - 1) s + p and stride t s over the sequence before the pooling; a Dense
after it reads every position, each weight spread over the positions its
input averaged. An activation between the pooling and the next layer stops
`siena prepare` (it would have to come before the pooling), and so does a
pooling at the end. Max pooling is not taken.

The input is a vector, or a sequence of positions with channels (a
convolutional network): channels last in Keras, channels first in PyTorch,
as each one keeps it.

### siena prepare

```sh
siena prepare NETWORK --model MODEL.keras --data DATA
siena prepare NETWORK --model MODEL.h5 --data DATA
siena prepare NETWORK --model MODEL.json --weights WEIGHTS.h5 --data DATA
siena prepare NETWORK --model model.py:MyNet --weights weights.pt --data DATA
```

`NETWORK` is the folder to write, created if missing. It gets `rede.json`
(the network in floating point), `rede_fixa.json` (in fixed point, with test
samples) and, if it has none, a `siena.toml` for an NPU.

**The data** is samples of the input, as the model takes them in training,
the more the better (thousands): the range of every layer is measured on
them.

| File | What it holds |
|---|---|
| `.npy` | one array, a sample per row: `(samples, inputs)`, or `(samples, time, channels)` for a sequence |
| `.npz` | the array `X` (or the first one), and optionally `y`: the class of each sample, to print the accuracy |
| `.csv` | a sample per line, numbers only, an optional header line |

**A PyTorch model.** A PyTorch weights file (`torch.save(model.state_dict(),
"weights.pt")`) does not hold the architecture, which is the code of
`forward`, so `siena prepare` runs `model.py` and builds `MyNet`: the class,
built without arguments; a call (`MyNet(7)`) or a variable that already is
the model also work, and without `--weights` the weights are the ones that
object has. Give it only a file of yours, and keep the training in it under
`if __name__ == "__main__":`, or it runs again (`siena prepare` warns when it
finds the training at the top level of the file). It needs torch: install
siena with it (`install.sh --pytorch`), or run `siena prepare` (or `siena
start`) in the environment where the model was trained.
Before anything
else, the network it read is computed on 256 random inputs and compared with
the model itself; if they differ, it stops.

A sample of the data has the shape the model takes, without the batch:
`(samples, 7)` for a vector, `(samples, 2, 32)` for 2 channels by 32
positions. The shape comes from the array; in a `.csv` a sample is a line,
flattened as `x.reshape(-1)` does, and `--shape 2x32` gives the shape. The
accelerator reads a sequence position by position, with the channels of a
position together, and PyTorch keeps it channels first: `siena prepare` puts
the inputs of every sample in the order of the accelerator, and `siena_io`
does the same with each sample you convert ([section 6](#how-to-connect)).
For a network that ends in a `Conv1d`, the same holds for the outputs.

**What it does.**

1. Reads the model: Dense and Conv1D layers (Linear and Conv1d in PyTorch),
   with the batch normalizations folded in. A Keras file is read without
   Keras; a PyTorch model is run, and checked against itself.
2. Runs the network in floating point over the data, and takes from the
   largest value each layer reaches the integer bits of its output. The
   integer bits of the weights come from the largest weight of each layer.
3. Chooses the fraction bits, FW for the weights and FA for the activations
   (the input included): it tries a grid of pairs against the network in
   floating point and keeps the one that takes the least memory with an
   error within the tolerance. The table it prints shows the pairs kept and
   the cheaper ones that were not. The grid runs on 2000 samples; the line
   `fixed` gives the error of the chosen pair on 20000 (all the data, if
   fewer), and says when it is more than the tolerance.
4. Writes the test samples: two corners first (every input at the top of its
   range, then at the bottom, so that saturation is tested), then
   `--samples` samples of the data (100). Their outputs are computed in numpy
   and again by SIENA's reference model, which must agree on every bit.

**The error.** For a classification it is the share of samples whose class
(the largest output) differs from the one of the network in floating point;
the tolerance is 1%. For a regression it is the mean distance to the
network in floating point, over the spread (standard deviation) of its
outputs; the tolerance is 1% of that spread. With more than one
output, it is a classification when the last layer had a softmax, when the
data has a `y` with one class per sample, or with `--classes`; `--task`
says it outright.

**Options.**

| Option | What it does |
|---|---|
| `--fw F --fa A` | the fraction bits by hand, no grid |
| `--tolerance P` | the error accepted when choosing, in percent (default 1) |
| `--word P` | the weights of every layer take P bits, each layer with its own fraction: P minus the integer bits its largest weight needs. A layer of small weights keeps the bits a single FW would leave unused; the NPU gets a shifter for the per-layer shifts |
| `--normalize` | each input becomes (x - mean) / std of the data, and the opposite is folded into the first layer, so every input gets the same precision. Only with a dense first layer. The mean and std go into `rede_fixa.json`, and `siena_io` applies them |
| `--classes g,q,w` | the names of the outputs of a classification, used in the report and by `siena_io.predicted_class` |
| `--samples N` | test samples besides the two corners (default 100) |
| `--shape 2x32` | the shape of one sample of a PyTorch model, without the batch, when the data does not say it (a `.csv`) |
| `--task` | `classification` or `regression`, when the guess is wrong |
| `--force` | write over an existing `rede_fixa.json` |

**The arithmetic,** as the reference model (`siena/reference.py`) and the
hardware do it: the weights are W x 2^FW rounded; each bias is b x
2^(FA+FW) rounded, plus half of 2^FW, so that the right shift of the
hardware rounds to the nearest instead of down; the accumulator is shifted
right by FW, goes through ReLU if the layer has it (a leaky ReLU of slope
2^-k shifts the negative values right by k more bits), saturates at the
width of the layer's output, and, in a layer with ReLU6, hard tanh or hard
sigmoid, is limited to the range, lo x 2^FA to hi x 2^FA rounded. A sigmoid
or tanh reads its table before the saturation: |x| without its low bits is
the index, and past the table the value is 1 (2^FA); a negative x gives
2^FA minus that for the sigmoid, and minus that for tanh.

### The scripts in tools/

The networks of this repository were prepared before `siena prepare`, with
the scripts in `tools/`, and their `rede_fixa.json` came from them:
`tools/quantiza_rede.py` for the jet networks (it reads the hls4ml jet
dataset, OpenML 42468, saved as
`networks/jet_tagger/dados/hls4ml_lhc_jets_hlf.pq`, which is not in git) and
`tools/quantiza_janelas.py` for `tile_cnn`. They still work, print in
Portuguese, and are run with `uv run` as their headers say.
`tools/exporta_keras.py` and `tools/exporta_pytorch.py` read the model with
the same code as `siena prepare` and write `rede.json`; the order of the
inputs of a PyTorch sequence they leave to you, in `ordem_entrada`. For a
new network, `siena prepare` is the way.

## 4. Configure the target

The first choice is the **architecture**, the way the hardware runs the
network. [Section 7](#7-which-architecture-and-how-large) explains the two
and how to choose; in short:

- `npu`: one set of MACs runs every layer, one after the other. Little area;
  the network can even be loaded after synthesis.
- `dataflow`: one block of hardware per layer, all working at once. More
  area, more samples per second.

```sh
siena init networks/my_net                              # an NPU, the default
siena init networks/my_net --architecture dataflow      # or dataflow
```

This writes `networks/my_net/siena.toml` with every key of that
architecture and a comment saying what each one takes. Keys that apply only
with another key's value are written commented out; uncomment the ones you
need. For example, an NPU with 16 MACs:

```toml
[target]
architecture = "npu"            # npu (one set of MACs runs every layer) | dataflow (hardware per layer)
macs = 16                       # MACs in parallel; rounded down to a power of 2 the network can use
loadable = false                # true: a load port, and the NPU runs other networks without a new synthesis
# networks = []                 # loadable: the other networks it must run, e.g. ["../jet_mlp_b"]
skip_zeros = false              # skip the zero weights (1 MAC, no conv1D)
# block_depth = 0               # fixed network: words in each bank of the weight memory: 0 (the depth that takes the fewest M10K) | 512 | 1024 | 2048 | 4096
# compress_weights = false      # fixed network, 1 MAC: weights Rice-coded without loss, decoded in hardware: less memory, more cycles
# decode_bits = 1               # compress_weights: bits the decoder reads per cycle: 1 | 2 | 4 | 8 (more logic, fewer cycles)
host = "none"                   # none | sapho (the NPU on the link of a SAPHO processor)
```

A key given where it does not apply is an error, not ignored: `networks`
with `loadable = false`, or `macs` in a dataflow target, stops with a message
that says why.

To keep more than one target for the same network, give each its own file:

```sh
siena init networks/my_net --architecture dataflow --file stream.toml
```

Every key is in the [reference](#reference-sienatoml) at the end.

The networks of this repository show the kinds of target:
`networks/jet_tagger/` has three files, `siena.toml` (a dataflow
accelerator), `family.toml` (a loadable NPU that also runs `jet_mlp_b`) and
`sapho_npu.toml` (an NPU on a SAPHO processor), and the stream input is in
`networks/tile_cnn/stream.toml`. Try `siena run networks/jet_tagger/family.toml`.

### Choosing by measuring: siena explore

Instead of guessing the size, generate the targets worth trying and compare
them:

```sh
siena explore networks/my_net            # generate and synthesize; cycles predicted
siena explore networks/my_net --test     # also simulate each one; cycles measured
```

It tries an NPU of 1, 2, 4... MACs, up to the most the network can use; an
NPU with compressed weights (`decode_bits` 1 and 8); one that skips zero
weights, when a fifth of them or more are zero; and, for a network of dense
layers, a handshake dataflow with L, 4L, 16L and 64L multipliers (L layers).
Each is generated into `networks/my_net/build/explore/` and synthesized with
Yosys, a few at a time, and the table goes to `explore.md` there. A target
is marked `*` when no other uses at most as many LUTs, multipliers and
memory blocks and at most as many cycles per sample, with fewer of one: the
choice is among the marked ones. The cycles the generator predicts are the
ones the test measures (all 13 targets of `jet_tagger` agree to the cycle);
`--test` checks it.

Then write the target you chose:

```sh
siena init networks/my_net --pick 4                    # siena.toml
siena init networks/my_net --pick 9 --file fast.toml   # or another file
```

Once a target is picked, the folders of the explored targets are removed:
only the numbers are needed from then on, and they stay in `explore.md` and
`explore.json`, so another `--pick` still works. The target chosen is
generated anew, in its own folder, by `siena run`.

The file has every key of that architecture, commented as `siena init`
writes them, with the keys of the target set. A `siena.toml` that is still
the one `siena prepare` or `siena init` wrote is replaced; one you changed
needs `--force`. Left out of the exploration:
the NPU on a SAPHO processor (its cycles are the program's), the loadable
NPU (it is chosen for what it runs, not for its size) and the stream input
(sized by the clock and the sample rate, which only you know).

## 5. Generate, test, measure

```sh
siena run networks/my_net                   # the three steps
siena run networks/my_net/stream.toml       # another target of the same network
```

Or one step at a time, for example to look at the Verilog before simulating:

```sh
siena generate networks/my_net
siena test networks/my_net
siena measure networks/my_net
```

The argument is a network folder (its `siena.toml` is used) or a `.toml`
file. Without one, the current folder.

**Where the output goes.** `build/NAME/` next to the configuration file,
where NAME is the network folder's name (with `_stream` and so on for the
other files): `networks/my_net/build/my_net/`. It does not depend on the
folder you run the command from. Change it with `[output] dir` in the file,
or with `--out DIR` on the command. `generate` writes over that folder each
time; it refuses a folder that is not an earlier SIENA output.

**How long it takes.** On the machine where this guide was written, `siena
run` took 37 s for `jet_tagger` with 133 multipliers, most of it in
`measure`.

## 6. Read the results and connect the accelerator

`build/NAME/` holds:

| File | What it is |
|---|---|
| `report.md` | what was generated, the test result and the area, for people |
| `siena.json` | the same, as data, for scripts; also what the configuration asked, and the project: the sources in order, the top module, the testbench |
| `net.v`, `npu.v`, `system.v` | the generated Verilog (which ones depends on the architecture) |
| `*.hex` | the memory contents: weights, biases, commands; a weight memory in banks has one file per bank, `pesos_0.hex`, `pesos_1.hex`...; with `compress_weights`, `pesos_rice.hex` (the coded weights) and `rice_camadas.hex` (each layer's code parameter and first word) in place of `pesos.hex` |
| `modules/` | copies of the hand-written SIENA modules this accelerator uses |
| `*_tb.v`, `*_x.hex`, `*_y.hex` | the testbench, its inputs and the expected outputs |
| `siena_io.py`, `siena_io.h` | the numbers of the network to the integers of the ports, and back |
| `load_NET.txt` | a loadable NPU only: the writes that load network NET, one per clock |

The folder does not depend on the repository: you can send it to someone
and it still simulates and synthesizes.

**The waveform.** `siena test --wave` (or `siena run --wave`) simulates with
Icarus and writes the waveform next to the testbench, `net_tb.fst` or
`npu_tb.fst`; open it with GTKWave or Surfer. The SAPHO testbench does not
write one yet.

**In AURORA**, if you use it: `siena generate --aurora` also writes
`NAME.spf`, and the folder opens as a project in the IDE, where `aurora sim`
runs the same simulation as `siena test` (with `--fast` for a SAPHO target).

**What the test checks.** Each test sample goes through the accelerator and
through the reference model (`siena/reference.py`), and every output bit
must be equal. Any difference is a FAIL, and the report lists the first ones.

**What the area is.** A Yosys estimate for the FPGA of `[measure]` (Cyclone
V by default, or Kintex UltraScale), before placement and routing: good to
compare accelerators with each other. Quartus may count the
same Verilog differently, and there is no maximum frequency here.

### How to connect

The last section of `report.md`, "How to connect", is written for the
accelerator in that folder:

- **the sources**, in order, to add to your project, and the memory files
  (`*.hex`). The Verilog reads them by a path relative to the output folder:
  in Quartus or Vivado, add that folder to the search path, or copy the
  files next to the project keeping their subfolders;
- **the ports**: name, direction, width and what each one does;
- **the numbers**: every value on a port is a signed integer n (two's
  complement) that stands for n / 2^F, F the fraction bits. The input of the
  network is round(x x 2^F) limited to the range of its first layer; an
  output is the word read as a signed integer divided by 2^F. The table
  gives F and the range for this accelerator, the order of the inputs (for
  a PyTorch sequence, where each element of `x.reshape(-1)` goes), what x is
  (with `--normalize`, the input after the normalization), and the classes,
  if the network has them;
- **one sample, cycle by cycle**, and the latency;
- **the instance**, to paste.

The protocol of each architecture, in short:

| Architecture | A sample goes in | The outputs come out |
|---|---|---|
| NPU | on `x_data`, one input per transfer: taken at a rising edge with `x_valid` and `x_ready` both 1 | on `y_data`, in groups of `macs`, one group per cycle with `y_valid` (no ready: capture it then); `done` after the last |
| NPU, `loadable = true` | the same, after loading the network: the lines of `load_NET.txt`, one per clock with `cfg_we` = 1 | the same |
| NPU, `host = "sapho"` | on `in`, taken at each rising edge with `req_in` = 1 | on `out`, one per rising edge with `out_en` = 1 |
| dataflow, handshake | on `x`, every input side by side: taken with `in_valid` and `in_ready` both 1 | on `y`, every output side by side, with `out_valid`, held until `out_ready` takes them |
| dataflow, stream | on `x`, one time step (or the whole vector) with `in_valid`, every K cycles or more | on `y` with `out_valid` for one cycle, a fixed latency later; no ready |

Every top has one clock, `clk`, and `rst`, active high and synchronous.

**siena_io.py and siena_io.h** do the conversions, with the numbers of this
accelerator written in:

```python
import siena_io
n = siena_io.to_hardware(sample)        # the real inputs of one sample -> integers (normalized first, with --normalize;
                                        # a PyTorch sample as x.reshape(-1), put in the order of the accelerator)
w = [siena_io.word(k) for k in n]       # as unsigned words of the port
y = siena_io.from_hardware(words)       # the words read from the output port -> real outputs (in the model's order)
siena_io.pack(n, bits), siena_io.unpack(bus, count, bits)    # inputs or outputs side by side on one bus
siena_io.predicted_class(y)             # the class with the largest output
```

```c
#include "siena_io.h"                   /* the names start with the name of the target */
int64_t n[MY_NET_INPUTS];
my_net_to_hardware(x, n);               /* double x[MY_NET_INPUTS] -> integers */
double y0 = my_net_from_hardware(word); /* a word read from the port -> a real output */
my_net_outputs_from_hardware(words, y); /* the words of one sample -> the real outputs, in the model's order */
```

From the command line, `python siena_io.py in 0.5 -1.25 ...` gives the input
words of one sample, `python siena_io.py out 3ffc0 ...` the real value of
output words, and `python siena_io.py check` converts the test samples of
the folder and back. Rounding is to the nearest, ties to even, as in
`siena prepare`. A network prepared before `siena prepare` does not keep
what its input is: the report says so, and says where it came from.

## 7. Which architecture, and how large

A layer of a network is a set of dot products: each output is the sum of its
inputs times their weights. Hardware does that with multipliers. The two
architectures differ in how those multipliers are spent over the layers.

```
 NPU                                         dataflow

 commands --> +--------------------+         x --> [ layer 1 ] --> [ layer 2 ] --> [ layer 3 ] --> y
              |  M MACs            |                 sample n        sample n-1      sample n-2
 x ---------> |  (all the layers,  | --> y
              |  one after the     |         every layer has its own multipliers and weights,
              |  other)            |         and all of them work at once, each on another sample
              +--------------------+
               activations and weights
               in memory
```

**NPU** (`architecture = "npu"`). One set of M MACs computes the first
layer, writes its outputs to the NPU's memory, then computes the second
layer from there, and so on. One command per layer says what to compute.
The network is in the commands and in the weight memory, not in the
hardware, so:

- the area is small and does not grow with the network, only the memories
  do;
- a sample takes the time of all the layers in a row, and the next sample
  waits for it;
- with `loadable = true` the NPU has a load port: the commands and weights
  of another network come in after synthesis. `networks` lists the other
  networks it must run (its *family*); the NPU is sized for the largest of
  them, and has only the blocks they use (conv1D window, ReLU, shifter...).
  With `loadable = false` the network is fixed in memories initialized at
  synthesis, and there is no load port;
- with `host = "sapho"` the NPU sits on link 0 of a SAPHO processor, which
  reads the inputs, hands them to the NPU and writes the outputs. YANC and
  the processor are used unchanged;
- with `compress_weights = true` (one MAC, the network fixed in memory) the
  weights are kept Rice-coded and a decoder gives them back to the MAC, one
  at a time, the same integers. Most weights are small, and their upper bits
  only repeat the sign: the code gives a small weight few bits and a large
  one more. The memory shrinks; the NPU waits while the decoder reads each
  code, `decode_bits` bits per cycle after the first ones. The latency SIENA
  predicts counts that wait, to the cycle.

**Dataflow** (`architecture = "dataflow"`), the name the literature gives
this architecture (hls4ml and FINN generate it too): the data flows through a
chain of layers, like an assembly line. Each layer is its own block of
hardware, with its own multipliers and its weights fixed at synthesis, and
the blocks are chained. While layer 2 works on one sample, layer 1 already
works on the next one, so the accelerator takes a new sample as soon as its
slowest layer is free, not when the whole network is done. It costs more
area, and changing the network means a new synthesis. The `input` key says
who sets the pace:

- `input = "handshake"`: the accelerator does, with valid and ready. The
  input waits while the first layer is busy. You give the number of
  multipliers (`multipliers`) and the planner spreads them over the layers
  for the lowest latency. Dense layers only.
- `input = "stream"`: the source does. A sample comes every K cycles and
  never waits, as at a detector; there is no ready. You give the clock and
  the sample rate, and the planner gives each layer the fewest multipliers
  that finish a sample in K cycles. Dense and conv1D layers.

**How to choose.**

| You need | Architecture |
|---|---|
| the smallest area, and the input can wait | `npu` |
| several networks on the same hardware, or a network that changes after synthesis | `npu`, `loadable = true` |
| the network as a peripheral of a SAPHO system | `npu`, `host = "sapho"` |
| the least memory, and many more cycles per sample are acceptable | `npu`, `macs = 1`, `compress_weights = true` |
| more samples per second than an NPU gives, and the input can wait | `dataflow`, `input = "handshake"` |
| a fixed rate the input cannot stop for (trigger, 40 MHz) | `dataflow`, `input = "stream"` |

**The size knob** trades area for time: `macs` in an NPU, `multipliers` in
a handshake dataflow, the clock in a stream dataflow. For `jet_tagger`:

| jet_tagger | latency | one input every | LUTs |
|---|---|---|---|
| NPU, `macs = 1` | 4288 cycles | 4288 cycles | about 340 |
| NPU, `macs = 16` | 320 cycles | 320 cycles | about 4000 |
| dataflow, handshake, `multipliers = 133` | 126 cycles | 44 cycles | about 15000 |

(From `results/`, Yosys, Cyclone V.) The NPU's "one input every" equals its
latency, because the next sample waits; the dataflow's is the time of its
slowest layer.

With one MAC the weights are nearly all the memory, and `compress_weights`
trades time for it. For `tile_cnn`, 10944 weights of 20 bits:

| tile_cnn, NPU, `macs = 1` | bits per weight | latency | LUTs | M10K |
|---|---|---|---|---|
| plain | 20 | 21147 cycles | 685 | 25 |
| `compress_weights`, `decode_bits = 1` | 13.1 | 268899 cycles | 722 | 17 |
| `compress_weights`, `decode_bits = 8` | 13.1 | 86529 cycles | 988 | 17 |

(Yosys, Cyclone V; `experiments/compressao_pesos`.) The code depends on the
weights: a network whose weights use their whole width gains less.

The same trade decided the TileCal experiment in `experiments/hits_online/`:
an NPU with 16 MACs, the most `tile_cnn` can use, takes a window every 1377
cycles (1432 behind the SAPHO link), far from one per bunch crossing; the stream dataflow takes one every
K cycles, with thousands of multipliers.

**Older names.** The pre-project report (`docs/notes/pre_projeto.md`) and
the tables in `results/` use the names SIENA had before:

| Before | Now |
|---|---|
| dedicated circuit, serial form | `npu`, `loadable = false` |
| dedicated circuit, layers form | `dataflow`, `input = "handshake"` |
| family mode | `npu`, `loadable = true` |
| `sapho_npu` mode | `npu`, `host = "sapho"` |
| `stream` mode | `dataflow`, `input = "stream"` |

### The stream input, for trigger

The detector gives one sample per bunch crossing, 40 MHz at the LHC, and
cannot wait. With `clock_mhz` a multiple K of `rate_mhz`, the accelerator
has K cycles per sample:

```toml
[target]
architecture = "dataflow"
input = "stream"
clock_mhz = 200          # K = 200 / 40 = 5 cycles per sample
rate_mhz = 40
multiply = "dsp"         # or "lut": the products in logic

[measure]
fpga = "kintex_ultrascale"
```

| tile_cnn, stream | K | multipliers |
|---|---|---|
| `clock_mhz = 40` | 1 | 21120 |
| `clock_mhz = 200` | 5 | 4311 |
| `clock_mhz = 320` | 8 | 2640 |
| `clock_mhz = 560` | 14 | 1523 |

(The planner's count, including the products that fall on the padding.)

**The input.** When the first layer is a conv1D, the accelerator takes one
time step per sample (one ADC value for a calorimeter channel), keeps the
last ones in a window as long as the first layer reads (7 for `tile_cnn`),
and gives one result per sample, for the window that ends there. A conv1D of
one position, its kernel as long as the window, is how an MLP reads the last
samples: its first dense layer written as that conv1D. When the first layer
is dense, the whole input vector comes in each sample. There is no `ready`:
`in_valid` may come every K cycles or more, never fewer.

**The test** feeds one sample every K cycles without a pause, and fails if an
output differs from the reference model, if two outputs are not exactly K
cycles apart, or if the latency is not the predicted one. For a conv1D
network the stream is the test windows one after the other, so the windows
in between mix two of them; each one is checked against the model all the
same.

**The clock is not checked.** `siena measure` gives the area for the chosen
FPGA; whether the accelerator closes timing at `clock_mhz` takes placement
and routing (Vivado, for Kintex UltraScale), which SIENA does not run. The
latency in nanoseconds in the report assumes it does. The multipliers and
the adder trees are pipelined for a fast clock, but no clock has been
measured yet.

## 8. When something goes wrong

| Message | What to do |
|---|---|
| `siena: command not found` | `uv tool update-shell`, then a new terminal |
| `networks/x has no siena.toml` | `siena init networks/x` |
| `... has no rede_fixa.json` | prepare the network first: `siena prepare`, [section 3](#3-bring-your-own-network) |
| `siena prepare needs numpy` (or `h5py`) | they come with siena: install it again (`uv tool install --editable .`), or `pip install numpy h5py` where siena runs |
| `layer X: ... is not supported` (or `layer X has activation ...`) | the model has a layer or an activation SIENA does not take: the message lists the ones it takes |
| `... has samples of N values, and the model takes M` | the data is not the model's input: one sample per row, as the model takes it in training |
| `a PyTorch model needs torch, and siena was installed without it` | run `install.sh` again with `--pytorch`, or run `siena prepare` or `siena start` in the environment where the model was trained, with siena installed there |
| `X.py seems to train the network when it runs` | the training is at the top level of the file, and would run again when siena builds the class: put it under `if __name__ == "__main__":` ([your first network](#your-first-network)) |
| `X.h5 holds weights only, not the architecture` | a Keras 2 file of `save_weights`: give the architecture too (`--model model.json --weights X.h5`), or save the model whole |
| `Which trained model? Found a.keras and b.keras: give --model.` | `siena start` asks nothing out of a terminal, or with `--plain` or `--json`: give the option the message names |
| the screen of `siena start` shows odd characters, or colors you do not want | `siena start --plain` prints lines instead of the screen; `NO_COLOR=1` leaves the colors out |
| `Unable to load dependency HDF5`, while installing | the Python has no ready package of h5py, and pip tried to build it: use a Python from 3.11 to 3.14 ([section 1](#1-install)) |
| `the model does not run on a batch of 2 samples of shape ...` | the shape of a sample is not the one the model takes: data in that shape, or `--shape`, like `2x32` |
| `x.foo() is not accepted; SIENA reads ...` | `forward` has an operation SIENA does not take; the message lists the ones it takes |
| `the network read does not compute what the model computes` | a bug of SIENA's PyTorch reader: send the model file |
| `none has ...: chosen the least error` | no pair of fraction bits reached the tolerance, and the one with the least error was taken: a larger `--tolerance`, `--word`, or `--fw` and `--fa` by hand |
| `... has not been explored` | `siena init --pick` reads the table of `siena explore`: run it first |
| `target.input = "fast": it takes "handshake" or "stream"` | every config error names the key and its valid values: fix that line |
| `target.mode is from an older siena` | the file is from before the architectures: rewrite `[target]` with `architecture`, using the table of old names in [section 7](#7-which-architecture-and-how-large), or write a new one with `siena init` |
| `target.networks only applies when loadable = true` | a key that needs another key's value: set that one, or remove this one |
| `unknown key mult; the valid ones are ...` | a misspelled key; the message lists the right ones |
| `... was not generated: run siena generate first` | `test` and `measure` work on an output that exists |
| `warning: ... changed after the output was generated` | you edited the file after `generate`: run `siena generate` (or `run`) again |
| `build/x exists and is not a SIENA output` | the output folder holds something else: choose another with `--out` |
| `test FAIL` | the report lists the first differing outputs. If the network files did not change, this is a SIENA bug: send the output folder |
| `iverilog not found` (or `yosys`, `verilator`) | install the OSS CAD Suite, then put its `bin/` on the PATH or set `SIENA_OSS_CAD`; `siena tools` shows what is found |
| `YANC not found` | only an NPU with `host = "sapho"` needs it: install YANC and set `SIENA_YANC` |
| `verilator (compiling ...) failed`, with `g++`, `c++`, `make` or `perl` not found | Verilator needs a C++ compiler, `make` and Perl, which the OSS CAD Suite does not carry: install them ([section 1](#1-install)) |
| `... was generated by an older siena` | the folder is from before AURORA became optional: run `siena generate` again |
| `aurora is not installed` | only `--aurora` needs AURORA: leave the option out |

## 9. What SIENA does not do yet

- **Other activations and layers in `siena prepare`.** ReLU, linear, ReLU6,
  hard tanh, hard sigmoid, a leaky ReLU of slope 2^-k, sigmoid and tanh (and
  a softmax at the end); GELU, SiLU, ELU and softplus would need tables of
  their own. Average pooling only; no max pooling, Conv2D or recurrent
  layers. The
  normalization of `--normalize` needs a dense first layer.
- **Vivado, for the stream input.** Not run yet. To check there: whether the
  accelerator closes timing at `clock_mhz` (and so whether the latency in ns
  holds), the area against the Yosys estimate, whether `multiply = "lut"`
  turns the constant weights (one cycle per sample) into fewer LUTs than
  Yosys does (about 60 per product in `jet_linear`), and whether Vivado
  honors the `use_dsp = "no"` attribute on the instances. It needs the part
  number of the Phase II FPGA; Kintex UltraScale is taken from a note, not
  confirmed.
- **The area of large stream accelerators.** `tile_cnn` at 200 MHz (4311
  multipliers) passed the test, but Yosys ran out of memory on a machine with
  7 GB after 26 minutes, so it has no area yet. Synthesize it on a larger
  machine, or in Vivado.
- **Quartus.** `siena measure` uses Yosys only. Quartus area and maximum
  frequency come from `experiments/quartus.py`, a research script, not run
  on this machine since the reorganization. The `multstyle = "logic"`
  attribute of the stream input has not been checked in Quartus either.
- **Every target in `siena explore` and `siena start`.** They try the NPU (1,
  2, 4... MACs, compressed weights, skipping zero weights) and the handshake
  dataflow. The stream dataflow, sized by the clock and the sample rate that
  only you know, the NPU on a SAPHO processor and the loadable NPU are
  written by hand in `siena.toml` ([section 4](#4-configure-the-target)).
  `siena start` also prepares with the defaults of `siena prepare` only.

## Reference: siena.toml

```toml
# name = "my_net"               # optional; the output folder's name

[target]
architecture = "npu"            # npu | dataflow
# ... the keys of the architecture, below

[test]
samples = 30                    # optional; how many test samples (default: all in rede_fixa.json)

[measure]
fpga = "cyclone_v"              # optional; cyclone_v | kintex_ultrascale

[output]
dir = "../../build/my_net"      # optional; relative to this file (default: build/NAME next to this file)
```

The default `name` is the network folder's name, plus `_STEM` for a file
other than `siena.toml` (`stream.toml` gives `my_net_stream`). Names take
letters, digits and `_`, up to 64 characters.

**`architecture = "npu"`**

| Key | Applies when | Takes | Default | What it does |
|---|---|---|---|---|
| `macs` | always | an integer, 1 or more | 1 | MACs in parallel, rounded down to a power of 2, to the outputs of the largest layer, and to a divisor of the filters of every conv1D |
| `loadable` | always | `true`, `false` | `false` | `true`: a load port, and the NPU runs the networks of `networks` without a new synthesis |
| `networks` | `loadable = true` | a list of folders | `[]` | the other networks the NPU must run, relative to this file, e.g. `["../jet_mlp_b"]` |
| `skip_zeros` | always | `true`, `false` | `false` | skip the zero weights (for pruned networks); only with 1 MAC and no conv1D |
| `block_depth` | `loadable = false` | `0`, `512`, `1024`, `2048`, `4096` | `0` | the words in each bank of the weight memory. Left free, Quartus builds the weights from the deepest blocks: `tile_cnn` (10944 x 20) took 30 M10K in 8K x 1 blocks, where 22 fit. So a weight memory deeper than 512 words is split in banks of power-of-2 depth, the last one rounded up, and the address chooses the bank. `0` takes the bank depth that needs the fewest Cyclone V M10K and, of those, the fewest banks (`tile_cnn`, 1 MAC: 5 x 2048 + 1024, 22 M10K). Shallower banks mean more banks and a wider multiplexer on the output. With `compress_weights` it is the Quartus `max_depth` of the coded weights instead |
| `compress_weights` | `loadable = false` | `true`, `false` | `false` | keep the weights Rice-coded, without loss, and decode them in hardware (`siena/rice.py`, `hardware/modules/npu/compress_weights/weights_rice*.v`): less memory, more cycles. Only with `macs = 1` and no `skip_zeros` |
| `decode_bits` | `compress_weights = true` | `1`, `2`, `4`, `8` | `1` | bits the decoder reads per cycle after the first ones of a code: `1` is the smallest decoder; more bits, more LUTs and fewer cycles |
| `host` | always | `"none"`, `"sapho"` | `"none"` | `"sapho"`: the NPU on link 0 of a SAPHO processor; with the network fixed in memory and no `skip_zeros` |
| `sapho_program` | `host = "sapho"` | `"loop"`, `"unrolled"` | `"loop"` | the processor's program: loops, or one line per word (fewer cycles, larger program) |
| `sapho_word_bits` | `host = "sapho"` | up to 32 | the activation width | the processor word |

**`architecture = "dataflow"`**

| Key | Applies when | Takes | Default | What it does |
|---|---|---|---|---|
| `input` | always | `"handshake"`, `"stream"` | `"handshake"` | who sets the pace: the accelerator (valid and ready) or the source (one sample every K cycles) |
| `multipliers` | `input = "handshake"` | an integer, 1 or more | one per layer | multipliers of the whole accelerator, spread over the layers for the lowest latency |
| `clock_mhz` | `input = "stream"` | an integer | 40 | the FPGA clock, a multiple of `rate_mhz` |
| `rate_mhz` | `input = "stream"` | an integer | 40 | samples per microsecond; K = `clock_mhz` / `rate_mhz` cycles per sample |
| `multiply` | `input = "stream"` | `"dsp"`, `"lut"` | `"dsp"` | the products in DSP blocks, or in logic |

**`[measure]`**

| Key | Takes | Default | What it does |
|---|---|---|---|
| `fpga` | `"cyclone_v"`, `"kintex_ultrascale"` | `"cyclone_v"` | the family `siena measure` synthesizes for |
