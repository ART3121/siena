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
| `tools/` | the generator: reference model, quantization, NPU compiler and NPU writer, circuit generators, synthesis; `templates/` holds the testbenches it fills |
| `experiments/` | demos that sweep the generator and write `results/`, training and analysis scripts |
| `networks/` | one folder per network: `rede.json` (float) and `rede_fixa.json` (fixed point, with test samples) |
| `results/` | measured tables and figures |
| `docs/` | visual identity, literature review, notes, and the study document (LaTeX) |

There is no fixed NPU in `hardware/`. The NPU is assembled by the compiler:
`tools/compila_npu.py` picks the blocks the networks use (conv1D window,
padding, per-position bias, variable shift, ReLU, sparse form) and
`tools/escreve_npu.py` writes a top, `build/<npu>/npu.v`, that instantiates
only those, from `hardware/modules/`. The folder of each NPU copies only the
modules that top uses.

## Requirements

- AURORA 1.1 with its bundle (Icarus Verilog, Yosys,
  YANC). The scripts call `aurora` and find the bundle through
  `aurora tools`.
- Python 3. The core tools use only the standard library. Training,
  analysis and Keras export need numpy, pyarrow or h5py; run them through
  `uv` as the header of each script says.
- Quartus, only for `tools/quartus.py` (`QUARTUS_ROOTDIR`).

## Running

SIENA's own modules, from `hardware/`:

```sh
aurora sim tb/dense_tb.v                 # also tb/mac_tb.v, tb/link_sapho_tb.v
aurora check --lint
```

The generator, from the repository root. Each generator prints the folder
it wrote; `aurora sim` inside that folder checks it.

```sh
python3 tools/compila_npu.py                                    # an NPU for jet_tagger and jet_mlp_b
(cd build/npu_jet_tagger_jet_mlp_b_m1 && aurora sim)            # both networks on the same NPU

python3 tools/gera_dedicado.py networks/jet_tagger --mult 133   # dedicated, 133 multipliers
(cd build/jet_tagger_m133 && aurora sim)

python3 tools/gera_sapho_npu.py networks/jet_tagger --mult 16   # SAPHO with a 16-MAC NPU on the link
(cd build/sapho_jet_tagger_link_m16 && aurora sim --fast)

python3 experiments/demo_npu.py          # sweeps; each writes its table to results/
python3 experiments/demo_dedicado.py
python3 experiments/demo_sapho.py
python3 experiments/demo_sapho_npu.py
python3 tools/sintetiza.py               # Yosys, Cyclone V
```

A single `siena` command, with one configuration file per network and an
AURORA project per output, is the next step and will replace these scripts.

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
