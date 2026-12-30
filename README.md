<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/identidade/siena-logo-fundo-escuro.svg">
    <img src="docs/identidade/siena-logo.svg" alt="SIENA: Synthesis of Inference Engines for Neural Acceleration" width="560">
  </picture>
</h1>

SIENA turns a trained network into a vendor-neutral Verilog accelerator for
an FPGA, checked bit for bit against a fixed-point model in Python. It
generates two architectures:

- **NPU**: one set of MACs runs every layer, one after the other, driven by
  one command per layer, with the activations and weights in memory. Small
  area; the input waits while a sample is computed. Options:
  - `loadable`: a load port, so the NPU runs other networks of its family
    with no new synthesis. The compiler sizes it for the set and leaves out
    the blocks none of them use.
  - `host = "sapho"`: the NPU as a peripheral of a SAPHO processor, over the
    `toma`/`cade` link, with no change to YANC or to the processor.
  - `compress_weights`: with one MAC, the weights kept Rice-coded without
    loss and decoded in hardware as the MAC asks for them. Less memory, more
    cycles.
- **Dataflow**: one block of hardware per layer, the layers working at once
  on different samples. More area, more samples per second; the network is
  fixed at synthesis. Two inputs:
  - `handshake`: valid and ready, the input waits; you give the number of
    multipliers.
  - `stream`: for trigger, one sample every K cycles of a clock K times the
    sample rate (40 MHz at the LHC), no stop on the input, fixed latency;
    you give the clock.

The [user guide](docs/guide.md#7-which-architecture-and-how-large) explains
both and how to choose.

Every accelerator is checked bit for bit in simulation; area comes from
Yosys and, for a few accelerators, from Quartus. The full pre-project
report, with every measurement, is in Portuguese in
[`docs/notes/pre_projeto.md`](docs/notes/pre_projeto.md).

## Getting started

**Read the [user guide](docs/guide.md).** It covers the whole workflow, from
a trained Keras or PyTorch model to an accelerator you know how to connect: install,
prepare the network, choose the target, generate, test, measure, and connect
it to the rest of the design. Its section 2 is ten minutes long.

What it needs:

| Dependency | Needed |
|---|---|
| Python 3.11 to 3.14, and [uv](https://docs.astral.sh/uv/) (or pip) | always; uv downloads a Python if needed |
| numpy and h5py | always; installed with siena |
| Icarus Verilog and Yosys, from the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build/releases) | to simulate and to measure the area |
| Verilator 5, with a C++ compiler, `make` and Perl (not in the OSS CAD Suite) | optional: faster tests of the stream dataflow and of an NPU on SAPHO |
| [YANC](https://github.com/nipscernlab/yanc) | only for an NPU on a SAPHO processor |
| torch | only for a PyTorch model: `".[pytorch]"`, or the training environment |

The installer puts in siena and, if they are missing, the simulators and
Yosys: through AURORA or the OSS CAD Suite, as you choose. On Linux and macOS:

```sh
curl -fsSL https://raw.githubusercontent.com/ART3121/siena/main/install.sh | sh
```

On Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/ART3121/siena/main/install.ps1 | iex
```

The guide's [Install](docs/guide.md#1-install) says what the installer does
and which step uses each dependency. From a clone, which brings the example
networks:

```sh
git clone https://github.com/ART3121/siena && cd siena
uv tool install --editable .              # the siena command, with numpy and h5py
siena tools                               # where the simulators, Yosys and YANC were found
siena run networks/jet_linear             # generate, test bit for bit, measure
```

```
generated  jet_linear: dataflow, handshake input: 5 multipliers (5), predicted latency 19 cycles, one sample every 20
test       PASS: 100 samples, latency 19 cycles, one every 20 cycles (Icarus Verilog)
measure    808 LUTs, 338 registers, 5 multipliers, 2 M10K, 0 MLAB (Yosys, Cyclone V)
report     networks/jet_linear/build/jet_linear/report.md
connect    networks/jet_linear/build/jet_linear/report.md, section "How to connect"; siena_io.py and siena_io.h convert the numbers
```

On Windows, Python and pip are enough: `python -m pip install --editable .`,
then `python -m siena` in place of `siena`.

For your own network, put the trained model and samples of its input in a
folder and let `siena start` take it from there, on one screen, asking what
it cannot find alone:

```sh
siena start my_net        # prepare, explore, choose, generate, test, measure
```

What the folder needs, for Keras and for PyTorch, and what most often gets
in the way: [your first network](docs/guide.md#your-first-network).

The same steps, one at a time:

```sh
siena prepare my_net --model model.keras --data samples.npy   # the network in fixed point, and a siena.toml
siena explore my_net                                         # the sizes worth trying, side by side
siena init my_net --pick 3                                   # the target you chose
siena run my_net                                             # generate, test, measure
```

A PyTorch model is the file that defines it and its `state_dict`:
`siena prepare my_net --model model.py:MyNet --weights weights.pt --data
samples.npy`, run where torch is installed.

The report of each accelerator ends with "How to connect": the ports, what
the numbers on them mean, one sample cycle by cycle and the instance to
paste.

AURORA is not needed. If it is installed, SIENA also finds the tools in its
bundle, and `siena generate --aurora` writes the output as an AURORA
project, to open it in the IDE.

What to generate is in `siena.toml`, in the network folder: the architecture,
how many MACs or multipliers, the options. `siena init networks/my_net` writes
one with every key and a comment on each. The guide explains how to
[configure the target](docs/guide.md#4-configure-the-target), and its
[reference](docs/guide.md#reference-sienatoml) lists every key, where it
applies, what it takes and its default.

## Layout

SIENA's own hardware and what SIENA generates never share a folder.

| Path | What it holds |
|---|---|
| `hardware/` | **SIENA's own hardware**, written by hand, with an AURORA project (`siena.spf`) to simulate the modules |
| `hardware/modules/common/` | pieces tied to no architecture: `requant` and `requant_bank` (both use them), `curve` (the table of a sigmoid or tanh), `ram` (the memories of the NPU) and `rom` (the weights of the dataflow) |
| `hardware/modules/npu/` | the NPU: `mac`, `lane_dec`, the activation memory and the pieces of `npu_*` the compiler picks for a network (the conv1D window and padding among them, `npu_act`, the activations past ReLU, and `npu_curve`, the lanes of a sigmoid or tanh) |
| `hardware/modules/npu/loadable/` | only with `loadable = true`: `npu_ninputs` |
| `hardware/modules/npu/skip_zeros/` | only with `skip_zeros = true`: `npu_agu_sparse`, `npu_lanes_sparse` |
| `hardware/modules/npu/compress_weights/` | only with `compress_weights = true`: the decoders of the Rice-coded weights (`weights_rice_serial`, `weights_rice`) |
| `hardware/modules/dataflow/handshake/` | the dataflow with `input = "handshake"`: `dense` (one layer) and its pieces (`dense_*`, `x_rot_reg`, `mac_par`) |
| `hardware/modules/dataflow/stream/` | the dataflow with `input = "stream"`: `stream_layer` (one layer) and its pieces (`stream_*`, `mac_tree`, `delay`) |
| `hardware/modules/sapho/` | the link of a SAPHO processor, outside the accelerator: `link_sapho` and its pieces (`link_*`), used with `host = "sapho"` |
| `hardware/tb/` | testbenches of the modules; `vectors/` is written by `tools/gera_vetores.py` |
| `build/` | **what SIENA generates** (not in git), next to each configuration (`networks/NAME/build/`) or, for the research scripts, at the root: one folder per accelerator, with its `siena.json` (sources, top module, testbench, interface) and a copy, in `modules/`, of the modules of `hardware/modules/` it uses. A folder can be sent alone: it simulates and synthesizes without the repository |
| `siena/` | **the `siena` package and command**. The generators, one module per architecture and option: `npu_compiler` (sizing, commands, the loadable NPU), `npu_writer` (the NPU top), `npu_fixed` (the network fixed in memory), `rice` (the code of the compressed weights), `npu_sapho` (on a SAPHO processor), `dataflow_handshake`, `dataflow_stream`. Around them: `prepare`, `keras_export` and `torch_export` (a Keras or PyTorch model to fixed point), `interface` (how to connect, and `siena_io`), `explore`, the reference model, simulation, synthesis, tool discovery, the configuration and the command line; `templates/` holds the testbenches it fills |
| `tools/` | the scripts that prepared the networks of this repository before `siena prepare` (`quantiza_rede`, `quantiza_janelas`; `exporta_keras` and `exporta_pytorch` now call the package), `pulsos_tile` (data for the example of the guide), and the vectors of the hand-written testbenches |
| `experiments/` | research: demos that sweep the generator and write `results/`, training, analysis, the synthesis and Quartus tables, and the baseline of the comparison, the network as a C± program on SAPHO (`gera_sapho.py`, `demo_sapho.py`) |
| `networks/` | one folder per network: `rede.json` (float), `rede_fixa.json` (fixed point, with test samples) and `siena.toml`, the target to generate (some have more targets: `family.toml`, `sapho_npu.toml`, `stream.toml`) |
| `results/` | measured tables and figures |
| `docs/` | visual identity, literature review, notes, and the study document (LaTeX) |
| `install.sh`, `install.ps1` | the installer: uv, the `siena` command, and the simulators and Yosys through AURORA or the OSS CAD Suite |

There is no fixed NPU in `hardware/`. The NPU is assembled by the compiler:
`siena/npu_compiler.py` picks the blocks the networks use (conv1D window,
padding, per-position bias, variable shift, ReLU, leaky ReLU, clip, the table of a sigmoid or tanh, sparse form) and
`siena/npu_writer.py` writes a top, `npu.v`, that instantiates only those,
from `hardware/modules/`. The folder of each NPU copies only the modules that
top uses.

## Research scripts

SIENA's own modules, from `hardware/`, with Icarus:

```sh
iverilog -grelative-include -I . -s dense_tb -o dense_tb.vvp $(find modules -name '*.v') tb/dense_tb.v
vvp -n dense_tb.vvp                      # also mac_tb, link_sapho_tb
```

or in AURORA, with the project `hardware/siena.spf`: `aurora sim
tb/dense_tb.v`, `aurora check --lint`.

The sweeps behind `results/`, from the repository root. They write to
`build/` with the parameters in the folder names.

```sh
python3 experiments/demo_npu.py
python3 experiments/demo_dedicado.py
python3 experiments/demo_sapho.py
python3 experiments/demo_sapho_npu.py
python3 experiments/sintetiza.py         # Yosys, Cyclone V
python3 experiments/quartus.py           # Quartus (QUARTUS_ROOTDIR)
```

Training, analysis, Keras and PyTorch export and quantization need numpy,
pyarrow, h5py or torch; run them through `uv` as the header of each script
says.

## Networks

| Folder | Shape | Source |
|---|---|---|
| `jet_tagger` | 16 -> 64 -> 32 -> 32 -> 5 | `KERAS_3layer`, hls4ml examples |
| `jet_podada` | same | `95pruned_retrained` weights of the same model |
| `jet_norm_lote` | same | `KERAS_3layer_batch_norm`, hls4ml examples |
| `jet_larga` | 16 -> 5 layers of 100 -> 5 | trained here |
| `jet_mlp_b` | 16 -> 32 -> 16 -> 5 | trained here |
| `jet_linear` | 16 -> 5 | trained here |
| `jet_conv` | 16x3 -> conv1D 14x8 -> conv1D 12x8 -> 32 -> 5 | trained here |
| `tile_cnn` | conv1D regression over sample windows | the group's reference CNN (DiogoCardinot/RedeNeuralConvolucionalFPGA) |

Downloaded datasets stay out of git (`networks/*/dados/`):

- `jet_tagger/dados/`: `hls4ml_lhc_jets_hlf` from OpenML (id 42468, CC BY,
  DOI 10.5281/zenodo.3602260).
- `jet_conv/dados/`: the first six validation files of the "HLS4ML LHC Jet
  dataset (30 particles)" (Zenodo, DOI 10.5281/zenodo.3601436, CC BY 4.0).

They are only needed to train, quantize or analyze again.

## License

SIENA is distributed under the [NIPS-CERN License](LICENSE), version 1.0:
free to use, study and modify, also inside companies; redistribution without
charge, under the same terms; commercial exploitation needs written
authorization from NIPS-CERN. The Portuguese text prevails over the English
translation.

These files are not covered by it and keep their authors' terms. Their
sources declare no license:

- `networks/jet_tagger/`, `networks/jet_podada/`, `networks/jet_norm_lote/`:
  the Keras models `KERAS_3layer*` from the hls4ml examples
  (fastmachinelearning/example-models), and the `rede.json` and
  `rede_fixa.json` taken from them.
- `networks/tile_cnn/`: `modelo_cnn.keras` from
  DiogoCardinot/RedeNeuralConvolucionalFPGA, `janelas.json` from the test
  windows of the SAPHO port (ClethieB-cmd/sapho_cnn), and the `rede.json`
  and `rede_fixa.json` taken from them.
