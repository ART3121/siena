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
- [7. Which mode, and how many multipliers](#7-which-mode-and-how-many-multipliers)
- [8. When something goes wrong](#8-when-something-goes-wrong)
- [9. What SIENA does not do yet](#9-what-siena-does-not-do-yet)
- [Reference: siena.toml](#reference-sienatoml)

## The workflow

```
 trained Keras model                         you
        |
        |  1. export      tools/exporta_keras.py      ->  rede.json        (float)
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
  which makes the test of the SAPHO modes some ten times faster. Separate
  installs of the three work as well.
- **YANC** ([github.com/nipscernlab/yanc](https://github.com/nipscernlab/yanc)),
  only for the `sapho` and `sapho_npu` modes: it compiles the C± program.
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
generated  jet_linear: layers form, 5 multipliers (5), predicted latency 19 cycles
test       PASS: 100 samples, latency 19 cycles, one every 20 cycles (Icarus Verilog)
measure    808 LUTs, 338 registers, 5 multipliers, 2 M10K, 0 MLAB (Yosys, Cyclone V)
report     build/jet_linear/report.md
```

- `generated`: what was written, and the latency the generator predicts.
- `test`: the circuit was simulated with the network's 100 test samples and
  every output bit matched the reference model. Latency is from the input
  accepted to the output valid; "one every" is how often it takes a new input.
- `measure`: the area that Yosys estimates for a Cyclone V.

`networks/jet_tagger/` has one target file for each mode: `siena.toml`
(dedicated), `family.toml`, `sapho.toml` and `sapho_npu.toml`. Try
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
```

It reads the files directly, without Keras, and prints each layer with its
size. `rede.json` is the network in floating point.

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

```sh
siena init networks/my_net                     # a dedicated circuit, the default
siena init networks/my_net --mode family       # or another mode
```

This writes `networks/my_net/siena.toml` with every key of the mode and a
comment saying what each one takes. Edit the values; for example:

```toml
[target]
mode = "dedicated"              # dedicated | family | sapho | sapho_npu
multipliers = 16                # multipliers of the whole circuit (the knob)
form = "auto"                   # auto (the lower latency) | layers | serial
skip_zeros = false              # serial form with 1 multiplier: skip the zero weights
```

To keep more than one target for the same network, give each its own file:

```sh
siena init networks/my_net --mode sapho --file sapho.toml
```

Every key is in the [reference](#reference-sienatoml) at the end. To choose
the mode and the number of multipliers, see [section 7](#7-which-mode-and-how-many-multipliers).

## 5. Generate, test, measure

```sh
siena run networks/my_net                   # the three steps
siena run networks/my_net/sapho.toml        # another target of the same network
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
command, where NAME is the network folder's name (with `_sapho` and so on for
the other files). Change it with `[output] dir` in the file, or with
`--out DIR` on the command. `generate` writes over that folder each time; it
refuses a folder that is not an earlier SIENA output.

**How long it takes.** On the machine where this guide was written, `siena
run` took 18 s for `jet_tagger/sapho.toml` (YANC compiles the processor and
Verilator simulates it) and 37 s for `jet_tagger` with 133 multipliers, most
of it in `measure`.

## 6. Read the results

`build/NAME/` holds:

| File | What it is |
|---|---|
| `report.md` | what was generated, the test result and the area, for people |
| `siena.json` | the same, as data, for scripts; also what the configuration asked, and the project: the sources in order, the top module, the testbench |
| `net.v`, `npu.v`, `system.v` | the generated Verilog (which ones depends on the mode) |
| `*.hex` | the memory contents: weights, biases, commands |
| `modules/` | copies of the hand-written SIENA modules this circuit uses |
| `*_tb.v`, `*_x.hex`, `*_y.hex` | the testbench, its inputs and the expected outputs |

The folder does not depend on the repository: you can send it to someone
and it still simulates and synthesizes.

**The waveform.** `siena test --wave` (or `siena run --wave`) simulates with
Icarus and writes the waveform next to the testbench, `net_tb.fst` or
`npu_tb.fst`; open it with GTKWave or Surfer. The SAPHO testbenches do not
write one yet.

**In AURORA**, if you use it: `siena generate --aurora` also writes
`NAME.spf`, and the folder opens as a project in the IDE, where `aurora sim`
runs the same simulation as `siena test` (with `--fast` for a SAPHO target).

**What the test checks.** Each test sample goes through the circuit and
through the reference model (`siena/reference.py`), and every output bit
must be equal. Any difference is a FAIL, and the report lists the first ones.

**What the area is.** A Yosys estimate for Cyclone V, before placement and
routing: good to compare circuits with each other. Quartus may count the
same Verilog differently, and there is no maximum frequency here.

## 7. Which mode, and how many multipliers

| Mode | What you get | Choose it when |
|---|---|---|
| `dedicated` | a circuit for this one network; changing the network means a new synthesis | the network is fixed and you care about latency or area |
| `family` | an NPU sized for a set of networks, loaded through a port after synthesis | several networks must share the same hardware |
| `sapho` | the network as a C± program on a SAPHO processor | as the baseline to compare against |
| `sapho_npu` | a SAPHO processor with the network's NPU on its link | the network is a peripheral of a SAPHO system |
| `stream` | a circuit that takes one sample every K cycles and never stops the input | trigger: one sample per bunch crossing, at 40 MHz |

**The multiplier knob** (`multipliers` in dedicated, `macs` in the others)
trades area for time. More multipliers, fewer cycles and more LUTs:

| jet_tagger, dedicated | latency | one input every | LUTs |
|---|---|---|---|
| `multipliers = 1` (serial) | 4288 cycles | 4288 cycles | about 340 |
| `multipliers = 16` (serial) | 320 cycles | 320 cycles | about 4000 |
| `multipliers = 133` (layers) | 126 cycles | 44 cycles | about 15000 |

(From `results/`, Yosys, Cyclone V.)

**`form` in dedicated mode.** `layers` gives each layer its own hardware,
and the layers work on different inputs at the same time; `serial` runs the
layers one after the other on the same NPU, with the network fixed in memory.
`auto` picks the one with the lower predicted latency. A network with conv1D
layers only has `serial`.

### The stream mode, for trigger

The detector gives one sample per bunch crossing, 40 MHz at the LHC, and
cannot wait. In `stream` mode the knob is the clock: with `clock_mhz` a
multiple K of `rate_mhz`, the circuit has K cycles per sample, and the
planner gives each layer the fewest multipliers that do its work in K
cycles. Every layer works on a different sample at once, so one sample goes
in and one result comes out every K cycles, with a fixed latency.

```toml
[target]
mode = "stream"
clock_mhz = 200          # K = 200 / 40 = 5 cycles per sample
rate_mhz = 40
multiply = "dsp"         # or "lut": the products in logic
fpga = "kintex_ultrascale"
```

| tile_cnn, stream | K | multipliers |
|---|---|---|
| `clock_mhz = 40` | 1 | 21120 |
| `clock_mhz = 200` | 5 | 4311 |
| `clock_mhz = 320` | 8 | 2640 |
| `clock_mhz = 560` | 14 | 1523 |

(The planner's count, including the products that fall on the padding.)

**The input.** When the first layer is a conv1D, the circuit takes one time
step per sample (one ADC value for a calorimeter channel), keeps the last
ones in a window as long as the first layer reads (7 for `tile_cnn`), and
gives one result per sample, for the window that ends there. When the first
layer is dense, the whole input vector comes in each sample. There is no
`ready`: `in_valid` may come every K cycles or more, never fewer.

**The test** feeds one sample every K cycles without a pause, and fails if an
output differs from the reference model, if two outputs are not exactly K
cycles apart, or if the latency is not the predicted one. For a conv1D
network the stream is the test windows one after the other, so the windows
in between mix two of them; each one is checked against the model all the
same.

**The clock is not checked.** `siena measure` gives the area for the chosen
FPGA; whether the circuit closes timing at `clock_mhz` takes placement and
routing (Vivado, for Kintex UltraScale), which SIENA does not run. The
latency in nanoseconds in the report assumes it does. The multipliers and
the adder trees are pipelined for a fast clock, but no clock has been
measured yet.

## 8. When something goes wrong

| Message | What to do |
|---|---|
| `siena: command not found` | `uv tool update-shell`, then a new terminal |
| `networks/x has no siena.toml` | `siena init networks/x` |
| `... has no rede_fixa.json` | do steps 1 and 2 of [section 3](#3-bring-your-own-network) first |
| `target.macs = 3: it takes a power of 2` | every config error names the key and its valid values: fix that line |
| `unknown key mult; the valid ones are ...` | a misspelled key; the message lists the right ones |
| `... was not generated: run siena generate first` | `test` and `measure` work on an output that exists |
| `warning: ... changed after the output was generated` | you edited the file after `generate`: run `siena generate` (or `run`) again |
| `build/x exists and is not a SIENA output` | the output folder holds something else: choose another with `--out` |
| `test FAIL` | the report lists the first differing outputs. If the network files did not change, this is a SIENA bug: send the output folder |
| `iverilog not found` (or `yosys`, `verilator`) | install the OSS CAD Suite, then put its `bin/` on the PATH or set `SIENA_OSS_CAD`; `siena tools` shows what is found |
| `YANC not found` | only the `sapho` modes need it: install YANC and set `SIENA_YANC` |
| `... was generated by an older siena` | the folder is from before AURORA became optional: run `siena generate` again |
| `aurora is not installed` | only `--aurora` needs AURORA: leave the option out |

## 9. What SIENA does not do yet

- **`siena prepare`.** Export and quantization are the scripts of section 3,
  each quantizer made for one kind of data. The plan is one command that
  takes the model, a data file and the fraction bits from `siena.toml`.
- **Vivado, for the stream mode.** Not run yet. To check there: whether the
  circuit closes timing at `clock_mhz` (and so whether the latency in ns
  holds), the area against the Yosys estimate, whether `multiply = "lut"`
  turns the constant weights (one cycle per sample) into fewer LUTs than
  Yosys does (about 60 per product in `jet_linear`), and whether Vivado
  honors the `use_dsp = "no"` attribute on the instances. It needs the part
  number of the Phase II FPGA; Kintex UltraScale is taken from a note, not
  confirmed.
- **The area of large stream circuits.** `tile_cnn` at 200 MHz (4311
  multipliers) passed the test, but Yosys ran out of memory on a machine with
  7 GB after 26 minutes, so it has no area yet. Synthesize it on a larger
  machine, or in Vivado.
- **Quartus.** `siena measure` uses Yosys only. Quartus area and maximum
  frequency come from `experiments/quartus.py`, a research script, not run
  on this machine since the reorganization. The `multstyle = "logic"`
  attribute of the stream mode has not been checked in Quartus either.
- **A board.** Everything is checked in simulation; nothing has run on an
  FPGA yet.

## Reference: siena.toml

```toml
# name = "my_net"               # optional; the output folder's name

[target]
mode = "dedicated"              # dedicated | family | sapho | sapho_npu | stream
# ... the keys of the mode, below

[test]
samples = 30                    # optional; how many test samples (default: all in rede_fixa.json)

[output]
dir = "../../build/my_net"      # optional; relative to this file (default: build/NAME in the current folder)
```

The default `name` is the network folder's name, plus `_STEM` for a file
other than `siena.toml` (`sapho.toml` gives `my_net_sapho`). Names take
letters, digits and `_`, up to 64 characters.

| Mode | Key | Takes | Default | What it does |
|---|---|---|---|---|
| dedicated | `multipliers` | an integer, 1 or more | 1 | multipliers of the whole circuit; in the serial form, rounded down to a power of 2 |
| | `form` | `"auto"`, `"layers"`, `"serial"` | `"auto"` | see [section 7](#7-which-mode-and-how-many-multipliers) |
| | `skip_zeros` | `true`, `false` | `false` | the serial form with 1 multiplier skips the zero weights (for pruned networks) |
| family | `macs` | a power of 2 | 1 | MACs of the NPU |
| | `networks` | a list of folders | `[]` | the other networks the same NPU must run, relative to this file, e.g. `["../jet_mlp_b"]` |
| | `skip_zeros` | `true`, `false` | `false` | with 1 MAC and no conv1D, skip the zero weights |
| sapho | `program` | `"loop"`, `"dirac"` | `"loop"` | a loop per layer, or the C± Dirac notation that YANC unrolls (faster, larger program) |
| | `word_bits` | 2 to 32 | 32 | the processor word; it must hold the largest sum of the network |
| sapho_npu | `macs` | an integer, 1 or more | 1 | MACs of the NPU on the link, rounded down to a power of 2 |
| | `program` | `"loop"`, `"unrolled"` | `"loop"` | loops, or one line per word (fewer cycles, larger program) |
| | `word_bits` | up to 32 | the activation width | the processor word |
| stream | `clock_mhz` | an integer | 40 | the FPGA clock, a multiple of `rate_mhz` |
| | `rate_mhz` | an integer | 40 | samples per microsecond; K = `clock_mhz` / `rate_mhz` cycles per sample |
| | `multiply` | `"dsp"`, `"lut"` | `"dsp"` | the products in DSP blocks, or in logic |
| | `fpga` | `"kintex_ultrascale"`, `"cyclone_v"` | `"kintex_ultrascale"` | the family `siena measure` synthesizes for |
