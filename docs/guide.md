# SIENA user guide

SIENA takes a trained neural network and gives you Verilog for an FPGA,
checked bit for bit against a model of the same network in fixed point, with
an area estimate. This guide goes from installing it to reading the results.

- [The workflow](#the-workflow)
- [1. Install](#1-install)
- [2. Try it with a network that is already here](#2-try-it-with-a-network-that-is-already-here)
- [3. Bring your own network](#3-bring-your-own-network)
- [4. Configure the target](#4-configure-the-target)
- [5. Generate, test, measure](#5-generate-test-measure)
- [6. Read the results](#6-read-the-results)
- [7. Which architecture, and how large](#7-which-architecture-and-how-large)
- [8. When something goes wrong](#8-when-something-goes-wrong)
- [9. What SIENA does not do yet](#9-what-siena-does-not-do-yet)
- [Reference: siena.toml](#reference-sienatoml)

## The workflow

```
 trained Keras or PyTorch model              you
        |
        |  1. export      tools/exporta_keras.py      ->  rede.json        (float)
        |                 or exporta_pytorch.py
        |  2. quantize    tools/quantiza_rede.py      ->  rede_fixa.json   (fixed point + test samples)
        |
        |  3. configure   siena init                  ->  siena.toml       (what to generate)
        |  4. generate    siena generate              ->  build/NAME/      (the Verilog and its testbench)
        |  5. test        siena test                  ->  PASS or FAIL     (bit for bit, in simulation)
        |  6. measure     siena measure               ->  LUTs, registers, multipliers, memory
        v
 build/NAME/report.md
```

Steps 1 and 2 prepare the network and are done once per network. They are
still two scripts in `tools/`; a `siena prepare` command will replace them
(see [section 9](#9-what-siena-does-not-do-yet)). Steps 3 to 6 are the
`siena` command; `siena run` does 4, 5 and 6 in one go.

## 1. Install

You need:

- **The OSS CAD Suite** ([github.com/YosysHQ/oss-cad-suite-build](https://github.com/YosysHQ/oss-cad-suite-build/releases)):
  Icarus Verilog for `siena test`, Yosys for `siena measure`, and Verilator,
  which makes the test of the SAPHO and stream targets some ten times faster. Separate
  installs of the three work as well.
- **YANC** ([github.com/nipscernlab/yanc](https://github.com/nipscernlab/yanc)),
  only for an NPU on a SAPHO processor (`host = "sapho"`): it compiles the C± program.
- **uv** ([docs.astral.sh/uv](https://docs.astral.sh/uv/)). It installs the
  `siena` command and fetches a suitable Python if the machine has none.
- **A clone of this repository**, for now: the preparation scripts (steps 1
  and 2) live in `tools/` and are not installed with the command.

```sh
git clone https://github.com/ART3121/siena
cd siena
uv tool install --editable .      # puts `siena` in ~/.local/bin
siena --version
```

If `siena` is not found, `~/.local/bin` is not on your PATH: run
`uv tool update-shell` and open a new terminal.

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
one with `bin/` and `SAPHO/`), then on the PATH. A tool marked `missing` is
needed only by the step that uses it.

**AURORA is optional.** If it is installed, SIENA also finds the tools in its
bundle, so nothing else is needed. `siena generate --aurora` writes the
output as an AURORA project as well, to open it in the IDE.

**On Windows** the AURORA bundle keeps only Yosys in `oss-cad-suite\bin`;
Icarus Verilog and Verilator come from MSYS2, in `msys\ucrt64\bin`. SIENA
looks in both. Verilator there is `verilator_bin.exe`, and SIENA runs it with
the compiler, the `make` and the Python of the same tree, so nothing has to
be on the PATH. `SIENA_OSS_CAD` can also point at an MSYS2 prefix of your
own, the folder that has `bin\iverilog.exe`.

With `--editable`, a `git pull` updates the command too. Without a clone (only
to generate from networks you already have in fixed point):
`uv tool install git+https://github.com/ART3121/siena`, and
`uv tool upgrade siena` to update.

## 2. Try it with a network that is already here

Every folder in `networks/` is ready: it has the network in fixed point
(`rede_fixa.json`) and a `siena.toml`. From the repository root:

```sh
siena run networks/jet_linear
```

```
generated  jet_linear: dataflow, handshake input: 5 multipliers (5), predicted latency 19 cycles
test       PASS: 100 samples, latency 19 cycles, one every 20 cycles (Icarus Verilog)
measure    808 LUTs, 338 registers, 5 multipliers, 2 M10K, 0 MLAB (Yosys, Cyclone V)
report     build/jet_linear/report.md
```

- `generated`: what was written, and the latency the generator predicts.
- `test`: the accelerator was simulated with the network's 100 test samples and
  every output bit matched the reference model. Latency is from the input
  accepted to the output valid; "one every" is how often it takes a new input.
- `measure`: the area that Yosys estimates for a Cyclone V.

`networks/jet_tagger/` has three target files: `siena.toml` (a dataflow
accelerator), `family.toml` (a loadable NPU that also runs `jet_mlp_b`) and
`sapho_npu.toml` (an NPU on a SAPHO processor). The stream input is in
`networks/tile_cnn/stream.toml`. Try
`siena run networks/jet_tagger/family.toml`.

## 3. Bring your own network

### What SIENA accepts

A Keras model (Keras 2: `model.json` + `weights.h5`; Keras 3: one `.keras`
file) made of these layers:

| Layer | Notes |
|---|---|
| `Dense` | |
| `Conv1D` | channels last, no dilation; padding `valid`, or `same` with stride 1 and an odd kernel |
| `Activation` | ReLU or linear. A softmax on the last layer is left out, since it does not change which output is largest. Any other activation (sigmoid, tanh) is not supported, and `quantiza_rede.py` does not warn: it treats it as linear |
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
| Softmax, LogSoftmax | only as the last operation, and left out as in Keras. Any other activation stops the export |
| `nn.BatchNorm1d` | folded into the weights of a neighbouring layer |
| `Flatten`, `Unflatten`, `view`, `reshape`, `flatten`, `unsqueeze`, `squeeze`, `permute`, `transpose` | only change the shape. PyTorch keeps a sequence channels first and `rede.json` keeps it position by position, so the exporter follows where each activation goes and reorders the weights |
| `Dropout`, `Identity` | removed |

A sum of branches, a concatenation, or a `forward` with a branch that
depends on the values stops the export: the network has to be a chain.

Make a folder for the network, for example `networks/my_net/`, and put the
model there.

### Step 1: export the model

```sh
# Keras 3, one file
uv run --no-project --python 3.12 --with h5py --with numpy \
    python tools/exporta_keras.py networks/my_net/model.keras networks/my_net/rede.json

# Keras 2, architecture and weights apart
uv run --no-project --python 3.12 --with h5py --with numpy \
    python tools/exporta_keras.py networks/my_net/model.json networks/my_net/weights.h5 networks/my_net/rede.json

# PyTorch: the file that defines the model, its state_dict, the shape of one sample
uv run --no-project --python 3.12 --with torch --with numpy \
    python tools/exporta_pytorch.py networks/my_net/model.py:MyNet networks/my_net/weights.pt 7 networks/my_net/rede.json
```

The Keras exporter reads the files directly, without Keras. Both print each
layer with its size. `rede.json` is the network in floating point.

The PyTorch exporter needs PyTorch, and runs `model.py`: a PyTorch weights
file (`torch.save(model.state_dict(), "weights.pt")`) does not hold the
architecture, which is the code of `forward`. Keep the training in that
file under `if __name__ == "__main__":`, or it runs again. `MyNet` is the
class, built without arguments; a call (`MyNet(7)`) or a variable that
already is the model also work, and without `weights.pt` the weights are
the ones that object has. The shape is of one sample, without the batch:
`7` for a vector of 7 numbers, `2x32` for 2 channels by 32 positions.

Before writing, the exporter computes `rede.json` on random inputs and
compares it with the model itself; if they differ, nothing is written.

When the input of the model has more than one channel, the input of the
exported network is the sequence position by position (the channels of a
position together), and not the flattened input tensor. The exporter says
so and writes the order in `rede.json`: a sample in the order of the
network is `x.reshape(-1)[ordem_entrada]`. The data given to the quantizer
has to be in that order.

### Step 2: quantize

Quantizing turns the weights into integers and chooses the bit width of each
layer from the range its signals reach on real data. It needs **data**, and
writes `rede_fixa.json` with test samples taken from that data. The bit
widths of each layer come out of the data; you choose the **fraction bits**:
FW for the weights and FA for the activations.

There are two quantizers today, each made for one kind of data:

**Classification, jet tagging style** (`tools/quantiza_rede.py`):

```sh
uv run --no-project --python 3.12 --with pyarrow --with numpy \
    python tools/quantiza_rede.py networks/my_net 10 4      # FW = 10, FA = 4
```

It takes its data from one of two places:

- **The hls4ml jet dataset**, for a network with the 16 jet features as
  input: OpenML dataset 42468 (`hls4ml_lhc_jets_hlf`), in parquet, saved as
  `networks/jet_tagger/dados/hls4ml_lhc_jets_hlf.pq`. It is not in git (80
  MB). The script finds by itself whether the network expects raw or
  normalized inputs and the order of the classes.
- **Your own data**: add to `rede.json` a key `"dados"` with the path,
  relative to the repository root, of an `.npz` file holding `X` (the inputs,
  already prepared as in training, one sample per row) and `classe` (the
  class of each sample), and a key `"classes"` with the class names in the
  order of the network outputs. `experiments/treina_conv.py` writes a
  `rede.json` this way.

**Regression over sample windows** (`tools/quantiza_janelas.py`), made for
the TileCal reference CNN (`networks/tile_cnn`):

```sh
uv run --no-project --python 3.12 --with numpy \
    python tools/quantiza_janelas.py networks/my_net 14 6
```

It reads `networks/my_net/janelas.json` (`{"janelas": [[sample, ...], ...]}`,
noise windows in ADC counts) and adds synthetic pulses. The pulse shape and
the input range are constants at the top of the script, written for the
TileCal CNN: check them before using it on another network.

With `--palavra P` the weights of every layer take P bits, and each layer
gets its own fraction: P minus the integer bits its largest weight needs.
A layer of small weights keeps the bits a single FW would leave unused, and
the NPU gets a shifter for the per-layer shifts. In tile_cnn, `--palavra 20`
gives the fractions 18, 16, 18, 14, 17 and, on the synthetic pulses, an
error of 0.085 counts on average against 0.198 with FW = 14 for every
layer, in the same 20-bit words. `--saida DIR` writes `rede_fixa.json` into
DIR instead of the network folder.

**Choosing FW and FA.** Each quantizer prints the accuracy (or the error)
in floating point and in fixed point:

```
  100000 jatos: acurácia 0.7637 em float, 0.7575 em ponto fixo, 95.38% das escolhas iguais
```

More fraction bits bring fixed point closer to float and make the hardware
wider. Start with the defaults (10 and 4 for classification, 14 and 6 for
windows), and raise them while the loss is too large. The values used are
stored in `rede_fixa.json` (`fracao_pesos`, `fracao_ativacoes`): keep them,
because quantizing again with other values gives another network. In this
repository, `jet_conv` was made with 10 and 6.

The scripts print in Portuguese, like the rest of `tools/`.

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

**Where the output goes.** `build/NAME/` under the folder where you run the
command, where NAME is the network folder's name (with `_stream` and so on for
the other files). Change it with `[output] dir` in the file, or with
`--out DIR` on the command. `generate` writes over that folder each time; it
refuses a folder that is not an earlier SIENA output.

**How long it takes.** On the machine where this guide was written, `siena
run` took 37 s for `jet_tagger` with 133 multipliers, most of it in
`measure`.

## 6. Read the results

`build/NAME/` holds:

| File | What it is |
|---|---|
| `report.md` | what was generated, the test result and the area, for people |
| `siena.json` | the same, as data, for scripts; also what the configuration asked, and the project: the sources in order, the top module, the testbench |
| `net.v`, `npu.v`, `system.v` | the generated Verilog (which ones depends on the architecture) |
| `*.hex` | the memory contents: weights, biases, commands; with `compress_weights`, `pesos_rice.hex` (the coded weights) and `rice_camadas.hex` (each layer's code parameter and first word) in place of `pesos.hex` |
| `modules/` | copies of the hand-written SIENA modules this accelerator uses |
| `*_tb.v`, `*_x.hex`, `*_y.hex` | the testbench, its inputs and the expected outputs |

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
and gives one result per sample, for the window that ends there. When the
first layer is dense, the whole input vector comes in each sample. There is
no `ready`: `in_valid` may come every K cycles or more, never fewer.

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
| `... has no rede_fixa.json` | do steps 1 and 2 of [section 3](#3-bring-your-own-network) first |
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
| `... was generated by an older siena` | the folder is from before AURORA became optional: run `siena generate` again |
| `aurora is not installed` | only `--aurora` needs AURORA: leave the option out |

## 9. What SIENA does not do yet

- **`siena prepare`.** Export and quantization are the scripts of section 3,
  each quantizer made for one kind of data. The plan is one command that
  takes the model, a data file and the fraction bits from `siena.toml`.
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
- **A board.** Everything is checked in simulation; nothing has run on an
  FPGA yet.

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
dir = "../../build/my_net"      # optional; relative to this file (default: build/NAME in the current folder)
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
