<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/identidade/siena-logo-fundo-escuro.svg">
    <img src="docs/identidade/siena-logo.svg" alt="SIENA: Synthesis of Inference Engines for Neural Acceleration" width="560">
  </picture>
</h1>

SIENA turns a trained network into vendor-neutral Verilog for an FPGA,
checked bit for bit against a fixed-point model in Python. It has five
modes:

- **dedicated**: a circuit written for one network, layered (one `dense`
  instance per layer) or serial (the NPU with the network fixed in memory),
  with the number of multipliers you ask for.
- **family**: one NPU that runs whatever network is loaded through its load
  port, with no new synthesis. The compiler sizes it for a set of networks
  and leaves out the blocks none of them use.
- **sapho**: the network as a C± program on a SAPHO processor, the baseline.
- **sapho_npu**: the network's NPU as a peripheral of a SAPHO processor,
  over the `toma`/`cade` link, with no change to YANC or to the processor.
- **stream**: for trigger, one sample every K cycles of a clock K times the
  sample rate (40 MHz at the LHC), with no stop on the input and a fixed
  latency; measured for Kintex UltraScale.

Everything here has been checked in simulation; area comes from Yosys and,
for a few circuits, from Quartus. Nothing has run on a board yet. The full
pre-project report, with every measurement, is in Portuguese in
[`docs/notes/pre_projeto.md`](docs/notes/pre_projeto.md).

## Getting started

**Read the [user guide](docs/guide.md).** It covers the whole workflow, from
a trained Keras model to a checked circuit: install, export, quantize,
configure, generate, test, measure, and how to read the results.

In short, with the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build/releases)
(Icarus Verilog, Verilator, Yosys) and [uv](https://docs.astral.sh/uv/)
installed, plus [YANC](https://github.com/nipscernlab/yanc) for the SAPHO
modes:

```sh
git clone https://github.com/ART3121/siena && cd siena
uv tool install --editable .          # the siena command
siena tools                           # where the simulators, Yosys and YANC were found
siena run networks/jet_linear         # generate, test bit for bit, measure
```

```
generated  jet_linear: layers form, 5 multipliers (5), predicted latency 19 cycles
test       PASS: 100 samples, latency 19 cycles, one every 20 cycles (Icarus Verilog)
measure    808 LUTs, 338 registers, 5 multipliers, 2 M10K, 0 MLAB (Yosys, Cyclone V)
report     build/jet_linear/report.md
```

AURORA is not needed. If it is installed, SIENA also finds the tools in its
bundle, and `siena generate --aurora` writes the output as an AURORA
project, to open it in the IDE.

Each network in `networks/` is ready to run. For your own network, the guide
shows the two preparation steps (export and quantize) that come first.

## Layout

SIENA's own hardware and what SIENA generates never share a folder.

| Path | What it holds |
|---|---|
| `hardware/` | **SIENA's own hardware**, written by hand, with an AURORA project (`siena.spf`) to simulate the modules |
| `hardware/modules/core/` | units: `mac`, `mac_par`, `requant`, `lane_dec`, the pieces of the dense layer (`dense_*`, `x_rot_reg`), of the NPU (`npu_*`), of the link (`link_*`) and of the stream layer (`stream_*`, `mac_tree`, `delay`) |
| `hardware/modules/mem/` | `rom`, `ram`, and the NPU activation memory |
| `hardware/modules/sys/` | blocks that only connect units: `dense` (one layer), `stream_layer` (one layer of the stream mode) and `link_sapho` (the SAPHO link to a network) |
| `hardware/tb/` | testbenches of the modules; `vectors/` is written by `tools/gera_vetores.py` |
| `build/` | **what SIENA generates** (not in git): one folder per circuit, with its `siena.json` (sources, top module, testbench) and a copy, in `modules/`, of the modules of `hardware/modules/` it uses. A folder can be sent alone: it simulates and synthesizes without the repository |
| `siena/` | **the `siena` package and command**: reference model, NPU compiler and NPU writer, circuit generators, simulation, synthesis, tool discovery, the configuration and the command line; `templates/` holds the testbenches it fills |
| `tools/` | steps not yet in the command: Keras export and quantization (`siena prepare` will take them), and the vectors of the hand-written testbenches |
| `experiments/` | research: demos that sweep the generator and write `results/`, training, analysis, the synthesis and Quartus tables |
| `networks/` | one folder per network: `rede.json` (float), `rede_fixa.json` (fixed point, with test samples) and `siena.toml`, the target to generate |
| `results/` | measured tables and figures |
| `docs/` | visual identity, literature review, notes, and the study document (LaTeX) |

There is no fixed NPU in `hardware/`. The NPU is assembled by the compiler:
`siena/npu_compiler.py` picks the blocks the networks use (conv1D window,
padding, per-position bias, variable shift, ReLU, sparse form) and
`siena/npu_writer.py` writes a top, `npu.v`, that instantiates only those,
from `hardware/modules/`. The folder of each NPU copies only the modules that
top uses.

## Research scripts

SIENA's own modules, from `hardware/`, with Icarus:

```sh
iverilog -grelative-include -I . -s dense_tb -o dense_tb.vvp modules/*/*.v tb/dense_tb.v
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

Training, analysis, Keras export and quantization need numpy, pyarrow or
h5py; run them through `uv` as the header of each script says.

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

## Verilog style

Small modules that do one thing, and blocks that only connect them: a
block in `sys/` declares wires, slices buses and instantiates units, with no
logic of its own. Registers stay inside the unit that uses them. Each file
has one module and a header block (module name, author, date, description),
4-space indentation, ANSI ports one per line with aligned types and widths,
named connections one per line, and synchronous reset. Optional blocks are
chosen by the generator, not by `generate`. Identifiers are in English,
except the SAPHO link pins (`toma`, `valeu`, `cade`, `taqui`, `toma_dado`,
`cade_dado`), which keep the processor's names.
