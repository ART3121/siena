<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/identidade/siena-logo-fundo-escuro.svg">
    <img src="docs/identidade/siena-logo.svg" alt="SIENA: Synthesis of Inference Engines for Neural Acceleration" width="560">
  </picture>
</h1>

SIENA turns a trained network into vendor-neutral Verilog for an FPGA,
checked bit for bit against a fixed-point model in Python. It has three
targets:

- **NPU**: one engine that runs whatever network is loaded through its load
  port, with no new synthesis. The compiler sizes it for a set of networks
  and leaves out the blocks none of them use.
- **Dedicated circuit**: written for one network, layered (one `dense`
  instance per layer) or serial (the NPU with the network fixed in memory),
  with the number of multipliers you ask for.
- **SAPHO + NPU**: the network as a peripheral of a SAPHO processor, over the
  `toma`/`cade` link, with no change to YANC or to the processor.

Everything here has been checked in simulation; area comes from Yosys and,
for a few circuits, from Quartus. Nothing has run on a board yet. The full
pre-project report, with every measurement, is in Portuguese in
[`docs/notes/pre_projeto.md`](docs/notes/pre_projeto.md).

## Layout

SIENA's own hardware and what SIENA generates never share a folder.

| Path | What it holds |
|---|---|
| `hardware/` | **SIENA's own hardware**, written by hand, with its AURORA project (`siena.spf`) |
| `hardware/modules/core/` | units: `mac`, `mac_par`, `requant`, `lane_dec`, the pieces of the dense layer (`dense_*`, `x_rot_reg`), of the NPU (`npu_*`) and of the link (`link_*`) |
| `hardware/modules/mem/` | `rom`, `ram`, and the NPU activation memory |
| `hardware/modules/sys/` | blocks that only connect units: `dense` (one layer) and `link_sapho` (the SAPHO link to a network) |
| `hardware/tb/` | testbenches of the modules; `vectors/` is written by `tools/gera_vetores.py` |
| `build/` | **what SIENA generates** (not in git): one folder per circuit, and each folder is an AURORA project of its own (`build/<circuit>/<circuit>.spf`) with a copy, in `modules/`, of the modules of `hardware/modules/` it uses. A folder can be sent alone: it simulates and synthesizes without the repository |
| `siena/` | **the `siena` package and command**: reference model, NPU compiler and NPU writer, circuit generators, synthesis, the configuration and the command line; `templates/` holds the testbenches it fills |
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

## Install

- AURORA 1.1 with its bundle (Icarus Verilog, Verilator, Yosys, YANC).
  `siena` calls `aurora` and finds the bundle through `aurora tools`.
- [uv](https://docs.astral.sh/uv/). It also fetches a Python (3.11 or
  newer) if the machine has none. The command needs nothing else.

```sh
uv tool install git+https://github.com/ART3121/siena    # the siena command, in ~/.local/bin
uv tool upgrade siena                                   # later, to update
```

To work on SIENA itself, from a clone: `uv tool install --editable .`, and
every change to the code takes effect at once.

## Using

A target is a `siena.toml` next to the network in fixed point:

```toml
[target]
mode = "dedicated"              # dedicated | family | sapho | sapho_npu
multipliers = 133               # multipliers of the whole circuit (the knob)
form = "auto"                   # auto (the lower latency) | layers | serial
```

| Mode | What it generates | Its keys |
|---|---|---|
| `dedicated` | a circuit for one network, layered or serial | `multipliers`, `form`, `skip_zeros` |
| `family` | an NPU sized for a set of networks, loaded after synthesis | `macs`, `networks`, `skip_zeros` |
| `sapho` | the network in C± on a SAPHO processor | `program` (`loop` or `dirac`), `word_bits` |
| `sapho_npu` | a SAPHO processor with the network's NPU on its link | `macs`, `program` (`loop` or `unrolled`), `word_bits` |

`siena init NETWORK --mode MODE` writes a commented file with every key of
the mode. A network can have more targets: `siena init NETWORK --mode family
--file family.toml`.

```sh
siena run networks/jet_tagger                  # generate, test and measure siena.toml
siena run networks/jet_tagger/family.toml      # another target of the same network
siena generate networks/tile_cnn               # or one step at a time
siena test networks/tile_cnn
siena measure networks/tile_cnn
```

The output goes to `build/NAME/` in the current folder (or `[output] dir`,
or `--out`), and is written over on each `generate`. It is an AURORA project
of its own: open it in the IDE, or run `aurora sim` there. `report.md` has
what was generated, the test and the area; `siena.json` has the same as data.
`test` checks every output bit against the reference model and fails on any
difference. `measure` is a Yosys estimate for Cyclone V, without placement
or routing.

## Research scripts

SIENA's own modules, from `hardware/`:

```sh
aurora sim tb/dense_tb.v                 # also tb/mac_tb.v, tb/link_sapho_tb.v
aurora check --lint
```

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
