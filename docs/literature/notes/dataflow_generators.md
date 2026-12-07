# Dataflow (one-circuit-per-network) NN accelerator generators for FPGAs, and tools that emit both a dataflow circuit and a programmable overlay (state on 2026-12-03)

Provenance tags used on every finding:

- **[F]** full text of the primary source read (PDF converted to text and read, or whole short document read)
- **[E]** primary source full text downloaded, only the excerpts found by keyword search were read
- **[D]** documentation, README or source code of the repository read directly (FINN was shallow-cloned, commit 2985f58 of 2026-11-12, branch main)
- **[W]** page read through the WebFetch summariser (a small model summarised the page; wording may be paraphrased)
- **[S]** search-result snippet only, primary source NOT opened
- **[API]** GitHub REST API field `pushed_at` / release `published_at`, queried 2026-12-03. `pushed_at` is the last push to any branch, so it can overstate real activity.

Anything not tagged this way is in an "Inferences" list.

## 1. FINN (AMD/Xilinx research): folding, HLS vs RTL blocks, HLS-free builds, vendor lock, release status

### Takeaway
FINN folds each layer with two integer parameters, PE (output parallelism) and SIMD (input parallelism), from PE=SIMD=1 (maximum folding, the default) up to full unrolling, restricted to divisors of the layer dimensions. Since v0.10 (April 2024) every layer is a backend-agnostic `HWCustomOp` specialised to an `_hls` (Vitis HLS over finn-hlslib) or `_rtl` (SystemVerilog in finn-rtllib) variant; RTL is preferred when its constraints hold, but several layers are still HLS-only, the RTL MVAU is DSP-primitive based, and the whole flow needs Vivado/Vitis 2024.2 and targets AMD parts only. Latest tag is v1.0.0-alpha (2026-09-06, pre-release); latest non-pre-release is v0.10.1 (2024-07-08).

### Cited Findings

Folding
- "Folding parameters (PE and SIMD) control the degree of parallelism for each hardware layer." PE = "Processing Elements - controls output parallelism"; SIMD = "controls input parallelism". Constraint for MatrixVectorActivation (MVAU): `MH % PE == 0 & MW % SIMD == 0`; for VectorVectorActivation (VVAU): `k_h * k_w % SIMD == 0 & channels % PE == 0`; Thresholding: `MH % PE == 0`; ConvolutionInputGenerator: `inp_channels % SIMD == 0`. The SWG's SIMD must equal the PE of a following VVAU or Pool, otherwise the result is functionally wrong. [D] ([docs/finn/reference/folding-constraints.rst](https://github.com/Xilinx/finn/blob/main/docs/finn/reference/folding-constraints.rst))
- "The PE and SIMD are set to 1 by default, so the result is a network of only HLS/RTL layers with maximum folding." Raising PE and SIMD raises performance. [D] ([docs/finn/nw_prep.rst](https://github.com/Xilinx/finn/blob/main/docs/finn/nw_prep.rst))
- Folding is set per layer in a JSON folding config, or automatically from a `target_fps` build option, which writes `auto_folding_config.json`. "Lower PE and SIMD values in your folding configuration - this trades throughput for lower resource usage". [D] ([FAQ](https://finn.readthedocs.io/en/latest/faq.html))
- FINN-R paper: concurrency parameters are P (PE duplication), Q (SIMD scaling) and M (multi-vector parallelisation); "we choose Q as a factor of C, P as a factor of C', and M as a factor of N'". Algorithm 1 ("Data Flow Balancing") starts from scaling 1 on all layers and repeatedly raises the parallelism of the layer with the largest A/M (the bottleneck) to "the next greater factor" while the design stays feasible. "The minimal DF implementation chooses a scaling of 1 for all parameters and all layers." [E] ([FINN-R, arXiv 1809.04570](https://arxiv.org/abs/1809.04570))
- The 2018 survey describes the original FINN core as the "Matrix-Vector-Threshold Unit (MVTU)", with "static schedules generated at compile time" and all weights on chip. [E] ([Venieris et al., arXiv 1803.05900](https://arxiv.org/abs/1803.05900))

HLS and RTL building blocks
- v0.10 release post: `HLSCustomOp` was split into `HWCustomOp` (shared), `HLSBackend` and `RTLBackend`; `step_convert_to_hls` became `step_convert_to_hw`; a new `step_specialize_layers` chooses HLS or RTL per node by rule or by user config. RTL variants existed for ConvolutionInputGenerator and FMPadding, and v0.10 added optimised RTL for Thresholding (binary search) and for MVAU/VVAU (multi-packed DSPs). The maintainers state they do not intend to abolish the HLS implementations. Recommended tool at that time: Vivado/Vitis 2022.2. [W] ([FINN discussion 1026](https://github.com/Xilinx/finn/discussions/1026))
- "HLS variants generate C++ code that calls finn-hlslib template functions. The generated code is synthesized by Vitis HLS to create RTL IP blocks." [D] ([hls-layers](https://finn.readthedocs.io/en/latest/implementation/hls-layers.html))
- "RTL variants generate SystemVerilog/Verilog HDL code that instantiates finn-rtllib modules." Each RTL layer has a SystemVerilog implementation plus a Verilog wrapper template because "Vivado IP Integrator expects Verilog (.v) files during IP stitching". RTL simulation uses XSI (Xilinx Simulator Interface). [D] ([rtl-layers](https://finn.readthedocs.io/en/latest/implementation/rtl-layers.html))
- Selection rule: "If a layer has both HLS and RTL variants available, RTL is preferred when constraints are satisfied. Otherwise, HLS is used as fallback." Documented RTL constraints: MVAU "2-8 bit signed weights/activations, no embedded threshold"; VVAU "Versal only, <=8 bit signed weights"; LayerNorm and ElementwiseBinary "Versal only, FLOAT32 only"; StreamingDataWidthConverter "Integer width ratio only". User override: node attribute `preferred_impl_style`. [D] ([specialization-rules](https://finn.readthedocs.io/en/latest/implementation/specialization-rules.html))
- Source code of `specialize_layers.py` (main, 2026-11-12): MVAU goes to RTL automatically only if input and weight widths are both >= 4 bits and `_mvu_rtl_possible` holds (weights signed, no embedded activation, and on DSP48E1 only narrow-range weights). Code comment: "for DSP48 we only support computations up to 8sx8u ... and for DSP58 we support up to 8sx9s". [D] ([specialize_layers.py](https://github.com/Xilinx/finn/blob/main/src/finn/transformation/fpgadataflow/specialize_layers.py))
- `matrixvectoractivation_rtl.py` asserts `resType != "lut"` with the message "LUT-based RTL-MVU implementation currently not supported!"; it has `pumpedCompute` (double-pumped DSPs) and selects a DSP58 or DSP48E2 version. [D] ([matrixvectoractivation_rtl.py](https://github.com/Xilinx/finn/blob/main/src/finn/custom_op/fpgadataflow/rtl/matrixvectoractivation_rtl.py))
- RTL MVU/VVU "Show and Tell": MACs per DSP are 1 for the HLS MVU; RTL DSP48E1/E2 gives 4 (4-bit) or 2 (5 to 8 bit); RTL DSP58 gives 3; RTL VVU exists only on DSP58. Claimed "2-4x improvement in MACs / DSP". Folding guidance: PE divisible by 4 (DSP48) or 3 (DSP58) at 4-bit; SIMD % 3 == 0 for DSP58. Thresholding must be standalone (`standalone_thresholds`). Files named: `mvu_4sx4u.sv`, `mvu_8sx8u_dsp48.sv`, `mvu_vvu_8sx9_dsp58.sv`. [W] ([FINN discussion 1021](https://github.com/Xilinx/finn/discussions/1021))
- Layers with an `_rtl` file in the repository on 2026-11-12: ConvolutionInputGenerator, Crop, ElementwiseBinary, FMPadding, HWSoftmax, HWWhere, InnerShuffle, LayerNorm, MVAU, Pad1d, PWPolyF, Requant, SelectToken, StreamingDataWidthConverter, StreamingFIFO, Thresholding, TLastMarker, VVAU, plus the `FINNLoop` container. Layers with an `_hls` file: CheckSum, Concat, Crop, DuplicateStreams, ElementwiseBinary, FMPadding_Pixel, GlobalAccPool, HWSoftmax, IODMA, LabelSelect, LayerNorm, Lookup, MVAU, OuterShuffle, Pool, Requant, Split, StreamingDataWidthConverter, Thresholding, Upsampler, VVAU. HLS-only therefore: CheckSum, Concat, DuplicateStreams, FMPadding_Pixel, GlobalAccPool, IODMA, LabelSelect, Lookup, OuterShuffle, Pool, Split, Upsampler. [D] ([rtl/](https://github.com/Xilinx/finn/tree/main/src/finn/custom_op/fpgadataflow/rtl), [hls/](https://github.com/Xilinx/finn/tree/main/src/finn/custom_op/fpgadataflow/hls))
- finn-rtllib directories on 2026-11-12: axi, axi_info, cdma, crop, dwc, dynload, eltwise, fetch_weights, fifo, fmpadding, inner_shuffle, input_gen, lastmarker, layernorm, memstream, mlo, mvu, pad1d, pwpolyf, requant, requantf, sim, skid, softmax_rtl, stream_tap, swg, thresholding, where. SWG templates: `swg_template_default.sv`, `swg_template_default_dynamic.sv`, `swg_template_parallel.sv`. [D] ([finn-rtllib](https://github.com/Xilinx/finn/tree/main/finn-rtllib))
- "On the RTL Implementation of FINN Matrix Vector Compute Unit": RTL gives much smaller circuits for small designs, up to about 15% more LUTs for large ones, far fewer flip-flops, about half the BRAM, up to 80% better critical path and at least 10x shorter synthesis time than HLS. [A] ([arXiv 2201.11409](https://arxiv.org/abs/2201.11409))
- Memory modes: `internal_embedded` (weights are constants in the circuit, not changeable at run time), `internal_decoupled` (weights in separate memories streamed to the compute unit, "enabling runtime weight updates via AXI-Lite interface"), `external` (weights streamed from outside, MVAU and VVAU only, "currently experimental"). [D] ([docs/finn/reference/mem-modes.rst](https://github.com/Xilinx/finn/blob/main/docs/finn/reference/mem-modes.rst))

Targets and vendor dependence
- "FINN generates a Vivado IP Integrator (IPI) design from the neural network with AXI stream (FIFO) in-out interfaces, which can be integrated onto any Xilinx-AMD FPGA as part of a larger system." Requirement: "Vivado/Vitis 2024.2 or later (for synthesis and simulation)". Pynq-Z1/Z2 were retired with the move to 2024.2. [D] ([getting_started](https://finn.readthedocs.io/en/latest/getting_started.html))
- "The layer-level IP blocks for HLS layers are generated by Vitis HLS"; "The top-level IP blocks are generated in Vivado IPI"; platforms are Zynq, Alveo (Vitis link) and Versal (VCK190; V80 through SLASH). [W] ([hw_build](https://finn.readthedocs.io/en/latest/hw_build.html))
- A case-insensitive search for "altera", "intel" and "quartus" over the `.rst`, `.md` and `.py` files of the cloned repository returned no relevant hit. [D] ([Xilinx/finn](https://github.com/Xilinx/finn))
- Searching finn-rtllib for `DSP48E1|DSP48E2|DSP58|xpm_|RAMB|LUT6|CARRY8|ram_style|use_dsp` hit 5 files in `mvu/`, 1 in `swg/`, 1 in `eltwise/` and none in the other directories. The pattern mixes true primitives with synthesis attributes, so it does not prove which files instantiate primitives. [D] ([finn-rtllib](https://github.com/Xilinx/finn/tree/main/finn-rtllib))
- The 2018 survey recorded FINN as generating "synthesisable Vivado HLS accelerators" for Zynq XC7Z020/XC7Z045 and KU115. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))

Releases and maintenance
- Releases: v1.0.0-alpha published 2026-09-06 (pre-release); v0.10.1 2024-07-08; v0.10 2024-04-02; v0.9 2023-02-10; v0.8.1 2022-07-14. v0.10.1 note: "unexpected behaviour for external mem mode, especially with the new RTL components". [API] ([releases](https://github.com/Xilinx/finn/releases))
- v1.0.0-alpha highlights: transformer support (Softmax, LayerNorm, dynamic MatMul); "Multi-Layer Offload (MLO) with FINNLoop", one hardware instance time-shared across repeated structures such as encoder layers instead of unrolling per layer; weight tiling with external DDR weights; FP32/FP16; RTL and HLS Softmax/LayerNorm; unified Pool layer replacing StreamingMaxPool; arbitrary-precision DSP-packed MVAUs "no longer limited to 4-bit and 8-bit"; pumped compute; finnxsi replaces pyverilator; Vivado/Vitis 2024.2 stable, 2025.1/2025.2 tested; U280 and Pynq-Z1/Z2 removed, U55C and AUP-ZU3 added; V80 via SLASH. [W] ([FINN discussion 1689](https://github.com/Xilinx/finn/discussions/1689))
- `FINNLoop` docstring: "meta/container node FINN loop which is a placeholder for a group of fpgadataflow nodes that have been separated out into a FINN-ONNX model of its own and are meant to be executed in a loop." Attributes include `body` (a graph) and `iteration`. [D] ([finn_loop.py](https://github.com/Xilinx/finn/blob/main/src/finn/custom_op/fpgadataflow/rtl/finn_loop.py))
- Xilinx/finn: last commit on main 2026-11-12, `pushed_at` 2026-12-02, 1102 stars. Xilinx/finn-hlslib ("Vitis HLS Library for FINN"): `pushed_at` 2026-12-02. [API][D] ([Xilinx/finn](https://github.com/Xilinx/finn), [Xilinx/finn-hlslib](https://github.com/Xilinx/finn-hlslib))
- FINN+ is a fork maintained at Paderborn University that "incorporates all upstream FINN development" and adds transformer support, automatic folding and FIFO sizing, multi-FPGA and Alveo flows, C++ drivers and a containerless install; `pushed_at` 2026-12-03. [D][API] ([eki-project/finn-plus](https://github.com/eki-project/finn-plus))

### Inferences
- With PE=SIMD=1 an MVAU computes one weight-activation product per clock into an accumulator, so it is a single time-shared MAC with a fixed counter-based sequencer; with PE=MH and SIMD=MW it is fully parallel. Number of cycles per output vector is (MH/PE)*(MW/SIMD). Deduced from the divisibility constraints and the "maximum folding" sentence; the formula itself was not read in a FINN document during this session.
- The folding range is therefore the full span from one MAC to fully parallel, but in divisor steps, not continuously.
- A design with zero Vitis HLS involvement looks feasible only for networks whose every node has an RTL variant satisfying its constraints: for example an MLP or conv net made of SWG, FMPadding, MVAU (signed weights, 4 to 8 bit or as widened in v1.0.0-alpha, standalone thresholds, DSP-based), Thresholding, DWC with integer ratio and FIFOs. A MaxPool (Pool), TopK (LabelSelect), GlobalAccPool, branch duplication (DuplicateStreams), Concat/Split, Upsampler or Lookup node forces Vitis HLS, and so does the IODMA of the shell. Deduced from the directory listings and the specialization rules; no FINN document read states "HLS-free build" as a supported mode.
- Even an all-RTL FINN design is not portable to Intel/Altera as emitted: stitching is done in Vivado IP Integrator, simulation uses XSI, and the RTL MVU is written around DSP48E1/DSP48E2/DSP58. The generic SystemVerilog blocks (FIFO, DWC, thresholding, SWG) may be portable by hand. Deduced from the docs and file names; nobody was found claiming an Intel port.
- The docs table says RTL MVAU supports "2-8 bit" while the code auto-selects RTL only from 4 bits and the v1.0.0-alpha notes speak of arbitrary precision. The three statements conflict; the code on main is the safest reference.

### Gaps
- No primary text was read that states whether the v1.0.0-alpha MLO loop body can serve a different network without resynthesis. The docstring suggests the loop body is extracted from the network itself.
- `internals.html` no longer exists on readthedocs (404); the classic FINN paper (arXiv 1612.07119) was not re-read here.
- Exact date of the last FINN release that still used Vivado HLS rather than Vitis HLS was not checked.

## 2. fpgaConvNet (Imperial College) and descendants: SDF model, folding, output, status

### Takeaway
fpgaConvNet models the network and the hardware as a synchronous dataflow graph and tunes it with four transformations; coarse-grained and fine-grained folding together span from fully parallel down to a single time-shared multiply-accumulate unit. The public backend is Vivado HLS (2019.1/2019.2) for Xilinx; later papers use an RTL backend referred to as "chisel" in the model package, whose repository is not public. All public repositories were last pushed in November 2024.

### Cited Findings
- Four SDF transformations: "(1) graph partitioning with reconfiguration, (2) coarse-grained folding, (3) fine-grained folding and (4) weights reloading". [F] ([arXiv 1711.08740](https://arxiv.org/abs/1711.08740))
- "Coarse-grained folding enables the tuning of the number of coarse units for each layer, spanning from a fully parallel implementation down to a single, time-shared compute unit. Fine-grained folding allows the configuration of the dot product implementation inside the convolutional units of a layer, spanning from a fully parallel implementation down to a single, time-shared multiply-accumulate unit." [F] ([arXiv 1711.08740](https://arxiv.org/abs/1711.08740))
- Partitioning with reconfiguration: one architecture per subgraph, full FPGA reconfiguration between subgraphs, amortised by batch processing. [F] ([arXiv 1711.08740](https://arxiv.org/abs/1711.08740))
- Weights reloading: "instead of generating a distinct, fixed architecture for each subgraph, a single flexible reference architecture is derived, by holistically optimising across all the subgraphs, which is capable of executing the workloads of all the subgraphs by operating in different modes". [F] ([arXiv 1711.08740](https://arxiv.org/abs/1711.08740))
- Survey comment on that mode: "Although this latency-driven design approaches the time-shared, single computation engine paradigm, the hardware stages that comprise the architecture are derived and customised based on the structure of the target network and still operate in a streaming manner." With SDF "a static schedule is generated to drive the datapath". [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- "fpgaConvNet generates its accelerators in Vivado HLS by Xilinx"; results on Zynq XC7Z020 and XC7Z045. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- fpgaconvnet-hls README: requires "Vivado HLS (2019.1, 2019.2)" and Python >= 3.8; generates an HLS project per partition from a JSON configuration and an ONNX model. `pushed_at` 2024-11-07. [D][API] ([fpgaconvnet-hls](https://github.com/AlexMontgomerie/fpgaconvnet-hls))
- fpgaconvnet-optimiser README: input ONNX model plus platform JSON, objective throughput or latency, optimiser simulated annealing; outputs a hardware topology prototxt, a report and a `scheduler.csv` "for running partitions". `pushed_at` 2024-11-07. [D][API] ([fpgaconvnet-optimiser](https://github.com/AlexMontgomerie/fpgaconvnet-optimiser))
- fpgaconvnet-model README shows `Parser(backend="chisel", quant_mode="auto")`. `pushed_at` 2024-11-07. [D][API] ([fpgaconvnet-model](https://github.com/AlexMontgomerie/fpgaconvnet-model))
- SMOF (2024): "We use fpgaConvNet as a code generator that translates the PyTorch description of the CNN to the RTL files, and stitches those files together to build the computational pipeline." Targets named: ZCU102, U200, VCU1525. SMOF adds partial offload of weights and activations to off-chip memory. [E] ([arXiv 2403.18921](https://arxiv.org/abs/2403.18921))
- `github.com/AlexMontgomerie/fpgaconvnet-chisel` returns HTTP 404 (API and web) on 2026-12-03. [API] ([URL tested](https://github.com/AlexMontgomerie/fpgaconvnet-chisel))
- fpgaHART (3D CNNs, same SDF lineage): generates "the design's synthesisable Vitis HLS code", optimises with coarse and fine transformations, built with Vitis HLS and Vivado 2021.2. [E] ([arXiv 2305.19896](https://arxiv.org/abs/2305.19896))
- f-CNNx (FPL 2018, multi-CNN): generates "synthesisable Vivado HLS"; architecture is "one dedicated engine per CNN, customised to its workload" plus a multi-CNN hardware scheduler that shares off-chip memory bandwidth with a static schedule. [E] ([arXiv 1805.10174](https://arxiv.org/abs/1805.10174))

### Inferences
- fpgaConvNet covers "fully parallel" and "time-shared MAC with a fixed, statically scheduled sequencer" from one description, and weights reloading adds a run-time-reconfigurable datapath. That third mode is still derived from one target network, so it is not an overlay for a family of networks. Deduced from the paper and the survey remark quoted above.
- The Chisel backend exists (model package option, SMOF's "RTL files") but its generator is not published, so an HLS-free fpgaConvNet cannot be reproduced from public code. Deduced from the 404 and the README.
- Status: unmaintained since November 2024 by the `pushed_at` evidence.

### Gaps
- The TNNLS 2018 journal version of fpgaConvNet (with the full folding algebra) was not read; only the 2017 workshop paper.
- SATAY and ATHEENA papers were not read.

## 3. HPIPE, HPIPE NX, H2PIPE (University of Toronto)

### Takeaway
HPIPE is a compiler that takes a TensorFlow graph and a DSP budget and writes a directory of Verilog files plus memory initialisation files: one specialised module per layer, chained as a pipeline, with zero-weight skipping. Area versus throughput is traded per layer by one integer, `n_channel_splits`, raised on the slowest layers until the DSP target is hit. It targets Intel Stratix 10 (later Stratix 10 NX tensor blocks and HBM in H2PIPE). No public repository was found.

### Cited Findings
- HPIPE "accepts a TensorFlow graph as input, performs per-layer optimizations, and produces a synthesizable verilog accelerator". Output: "a directory containing a series of verilog files that implement the input neural network, and a number of memory initialization files that contain compressed weights and auxiliary data". [F] ([arXiv 2007.10451](https://arxiv.org/abs/2007.10451))
- "Our compiler accepts a TensorFlow graph, a DSP target ..."; "our convolution module has an n_channel_splits parameter that allows us to unroll the computation of output activations along the input channel dimension. With an analytic model that estimates the throughput of a convolution operation, given this parameter, we can loop over the slowest operations and increment n_channel_splits until we hit the DSP Target." Balancing gives "a throughput improvement of 30x versus the unbalanced design" with a runtime of "only a few seconds". [F] ([arXiv 2007.10451](https://arxiv.org/abs/2007.10451))
- `n_channel_splits` "is the number of Weight Buffers, Input Buffer Controllers, Input Activation Buffers, and X Muxes we instantiate. It also controls the number of multipliers; however, it does not control the number of accumulators"; additional DSPs are chained with the DSP chain-out, only the last one accumulating. [F] ([arXiv 2007.10451](https://arxiv.org/abs/2007.10451))
- Sparsity: weights stored compressed with run lengths and X indices; zero weights are skipped. Per-operation precision file; experiments at 16-bit fixed point. Abstract: sparse ResNet-50 at 4550 images/s at batch size 1 on a Stratix 10 2800. [F] ([arXiv 2007.10451](https://arxiv.org/abs/2007.10451))
- Boutros, Arora, Betz (2024): HPIPE "builds a unique processing module for each layer in a CNN and chains them using latency-insensitive FIFOs", for "persistent CNNs, where all the weights can be stored in the on-chip SRAMs". [E] ([arXiv 2404.10076](https://arxiv.org/abs/2404.10076))
- H2PIPE (2024): later HPIPE versions have "different compute units for traditional, depthwise and pointwise convolutions, sparse (zero-weight-skipping) convolutions, and convolutions mapped to AI optimized tensor blocks"; H2PIPE adds High-Bandwidth Memory for weights; the compiler "chooses the amount of parallelism in each layer". [E] ([arXiv 2408.09209](https://arxiv.org/abs/2408.09209))
- HPIPE was ported to 8-bit precision and restructured to use the Stratix 10 NX AI tensor blocks. [S] ([H2PIPE HTML](https://arxiv.org/html/2408.09209v1))

### Inferences
- HPIPE has no cross-layer resource sharing: every layer keeps its own module. Within a layer, the minimum is `n_channel_splits` = 1 (one multiplier chain serving the whole layer serially), so each layer individually spans from one time-shared multiplier upward. Deduced from the description of the parameter; the paper does not state the minimum explicitly.
- The emitted RTL is plain Verilog, but the architecture is tuned to Intel DSP block chaining, M20K memories and, in HPIPE NX, AI tensor blocks, so it is Intel-oriented in practice. Deduced from the text; no statement on Xilinx portability was found.
- The word "Python" does not appear in the HPIPE paper text; the implementation language of the compiler is not stated there.

### Gaps
- The HPIPE NX paper (FPT 2021) was not found in open full text; its throughput numbers are not recorded here.
- No public HPIPE or H2PIPE repository was found; maintenance status is unknown beyond the 2024 paper.

## 4. Other generators: NN2FPGA, fpgaHART, DNNWeaver, Haddoc2, NNgen, chisel4ml, LogicNets/PolyLUT/NeuraLUT, DeepHLS, CNN2Gate, PipeCNN, Caffeinated FPGAs, MASE, hls4ml, others

### Takeaway
Generators that emit HDL with no HLS tool in the loop are Haddoc2 (VHDL, fully unrolled only), NNgen (Verilog via Veriloggen, per-axis parallelism attributes), HPIPE (Verilog), DNNWeaver and AccDNN/DNNBuilder (Verilog templates), chisel4ml (Chisel to FIRRTL/SystemVerilog, fully parallel), the LUT-network family (Verilog netlists, fully unrolled), FINN's RTL path and da4ml. Almost all the rest (fpgaConvNet-HLS, fpgaHART, f-CNNx, NN2FPGA, hls4ml, DeepHLS, HybridDNN) depend on Vivado/Vitis HLS, and PipeCNN, CNN2Gate and Caffeinated FPGAs on vendor OpenCL.

### Cited Findings

Haddoc2
- "Using a Caffe model, Haddoc2 generates a hardware description of the network (in VHDL-2008) which is constructor and device independent"; "Direct Hardware Mapping"; option `--nbits` (default 8); Quartus II or Vivado optional for synthesis; "Be sure to synthesize your project in VHDL 2008 mode". `pushed_at` 2020-06-17. [D][API] ([DreamIP/haddoc2](https://github.com/DreamIP/haddoc2))
- Paper: multipliers are specialised to constant weights, which "requires to re-synthesize the VHDL design whenever parameters values are changed"; LeNet-5 at 5 bits fitted on an Intel Cyclone V 5CGXFC9E7 only after using logic-element constant multipliers (a DSP-based version needed 72x the device, a generic logic version 3.8x). [E] ([arXiv 1712.04322](https://arxiv.org/abs/1712.04322))
- "Haddoc2 does not support partial unrolling and, therefore, given a target device, the maximum model size can be quickly bounded either by the available logic or on-chip storage." [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))

NNgen
- "NNgen generates a Verilog HDL source code and an IP-core package (IP-XACT) of a DNN accelerator from an input model definition"; backend is Veriloggen, "an open-sourced mixed-paradigm high-level synthesis compiler in Python"; models are written in the NNgen Python API or imported with `ng.from_onnx`; integer only. [D] ([NNgen/nngen](https://github.com/NNgen/nngen))
- "The default hardware organization is not properly parallelized." Parallelism is set per operator with attributes `par_ich` (input channel), `par_och` (output channel), `par_col`, `par_row`. The output is "an all-inclusive dedicated hardware design ... which includes parallel processing elements, on-chip memories, on-chip network between the processing elements and the on-chip memories, a DMA controller ... and FSM-based control circuits". Three outputs: Veriloggen object, IP-XACT, Verilog text. Simulation with Icarus or Verilator. [D] ([NNgen/nngen](https://github.com/NNgen/nngen))
- `pushed_at` 2023-10-17, 370 stars. [API] ([NNgen/nngen](https://github.com/NNgen/nngen))

chisel4ml
- "open-source library for generating highly-parallel dataflow style hardware implementations of Deeply Quantized Neural Networks"; input QONNX (Brevitas, QKeras); emits a FIRRTL file ("this can be converted to verilog using firtool") and SystemVerilog when Verilator is used. `pushed_at` 2025-01-22. [D][API] ([cs-jsi/chisel4ml](https://github.com/cs-jsi/chisel4ml))
- Paper (Vreca et al., Electronics 14(5):849, 2025): fully parallel direct-logic implementations, generated in about two orders of magnitude less time than HLS-based flows; slides note that hls4ml, unlike chisel4ml's direct-logic mode, lets the designer trade parallelism against size. [S] ([MDPI Electronics](https://mdpi.com/2079-9292/14/5/849))

LUT-based networks
- LogicNets: networks trained so they "can be directly converted to a netlist of truth tables"; the flow converts "them to Verilog netlists"; designs are "highly pipelinable" and fully unrolled. Requires Vivado. `pushed_at` 2024-06-12. [E][D][API] ([arXiv 2004.03021](https://arxiv.org/abs/2004.03021), [Xilinx/logicnets](https://github.com/Xilinx/logicnets))
- PolyLUT: "Each L-LUT is converted to Verilog RTL, by writing out the truth tables as read-only memories"; README requires Vivado. [E][D] ([arXiv 2309.02334](https://arxiv.org/abs/2309.02334), [MartaAndronic/PolyLUT](https://github.com/MartaAndronic/PolyLUT))
- NeuraLUT: pipeline is training, conversion of each sub-network to an L-LUT, RTL file generation; repository now carries NeuraLUT-Assemble (FCCM 2025) and a ReducedLUT branch; experiments with Vivado 2020.1; `pushed_at` 2025-08-20. [E][D][API] ([arXiv 2403.00849](https://arxiv.org/abs/2403.00849), [MartaAndronic/NeuraLUT](https://github.com/MartaAndronic/NeuraLUT))

DNNWeaver
- v1: "generates portable RTL in Verilog and has been reported to target both SoCs and server-grade FPGAs from both Xilinx and Intel, including the Xilinx Zynq XC7Z020 SoC and the larger Intel Stratix V GSD5 and Arria 10 GX115". Hardware is "a parametrised architectural template" of Processing Units, each with an array of Processing Elements; the number of PUs and PEs per PU is tuned to the input CNN and the device. The CNN is mapped to a dataflow IR where "each node represents an instruction from DnnWeaver's custom instruction set, with one instruction associated with each layer". The survey lists it under single computation engines. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- v2 README: "open-source framework for accelerating Deep Neural Networks (DNNs) on FPGAs", Vivado 2018.2, Apache 2.0, copyright 2018. [D] ([hsharma35/dnnweaver2](https://github.com/hsharma35/dnnweaver2))
- A 2023 paper is reported to describe DNNWeaver and NNgen as compilers that "do not rely on HLS" and are "parameterized/templatized RTL generators". [S] ([OpenHLS, arXiv 2302.06751](https://arxiv.org/abs/2302.06751))

DNNBuilder / AccDNN, DNNExplorer, HybridDNN (see also section 5)
- DNNBuilder (ICCAD 2018): fine-grained layer-based pipeline with a column-based cache, "high-quality RTL neural network components", automatic DSE; evaluated on XC7Z045 and KU115. IBM/AccDNN is described as "A compiler from AI model to RTL (Verilog) accelerator in FPGA hardware with auto design space exploration", taking Caffe models. [S] ([IBM Research record](https://researcher.watson.ibm.com/publications/dnnbuilder-an-automated-tool-for-building-high-performance-dnn-hardware-accelerators-for-fpgas), [IBM/AccDNN](https://github.com/IBM/AccDNN))

NN2FPGA
- Framework from Politecnico di Torino (Bosio, Minnella, Urso, Casu, Lavagno, Lazarescu, Pasini), IEEE TCAD, DOI 10.1109/TCAD.2024.3507570; binary integer programming allocates resources per layer; flow goes from quantized model to bitstream through Vitis HLS; Xilinx boards; reports 3x to 7x throughput over earlier HLS-based work on ResNet8, ResNet20, MobileNetV2. [S] ([PoliTo record](https://iris.polito.it/retrieve/handle/11583/2994852/769057))

PipeCNN, CNN2Gate, Caffeinated FPGAs
- PipeCNN: "OpenCL-based FPGA Accelerator"; compiled with Intel OpenCL SDK Pro 20.1 and Xilinx Vitis 2020.1; boards Arria 10 GX1150, U50, ZCU102, ZC706; design space parameters `VEC_SIZE`, `LANE_NUM`, `CONV_GP_SIZE_X`. `pushed_at` 2022-02-14. [D][API] ([doonny/PipeCNN](https://github.com/doonny/PipeCNN))
- CNN2Gate: "built on top of a modified version of PipeCNN"; ONNX parser; Intel OpenCL synthesis; DSE by a reinforcement learning agent; AlexNet and VGG-16 on Intel platforms. [E] ([arXiv 2004.04641](https://arxiv.org/abs/2004.04641))
- Caffeinated FPGAs: "a version of Caffe with FPGA kernels for forward and backward: convolution, relu, max pooling, and inner product. These kernels target the Xilinx SDAccel OpenCL environment" (SDAccel 2016.3). `pushed_at` 2017-12-20. [D][API] ([dicecco1/fpga_caffe](https://github.com/dicecco1/fpga_caffe))

DeepHLS
- Malardalen University toolchain (ICECS 2020) that turns a Keras DNN into flat synthesizable C for HLS tools, with quantization analysis; claims scalability to VGG. [S] ([project page](https://www.es.mdh.se/hero/?p=970))

MASE
- Paper title: "A Dataflow Compiler for Efficient LLM Inference using Custom Microscaling Formats"; maps models "onto dataflow architectures". Repository DeepWok/mase, `pushed_at` 2026-09-17, 205 stars. [E][API] ([arXiv 2307.15517](https://arxiv.org/abs/2307.15517), [DeepWok/mase](https://github.com/DeepWok/mase))

hls4ml (brief)
- "In hls4ml, this is configured with a multiplier 'reuse factor' ... With a reuse factor of one, the computation is fully parallel. With a reuse factor of R, 1/R of the computation is done at a time". [E] (text matches the JINST 2018 hls4ml paper, [arXiv 1804.06913](https://arxiv.org/abs/1804.06913); the copy read was a local file whose identifier was not verified)
- Repository `pushed_at` 2026-12-03, 2232 stars. [API] ([fastmachinelearning/hls4ml](https://github.com/fastmachinelearning/hls4ml))
- da4ml (distributed arithmetic for hls4ml) "can generate synthesizable RTL directly", letting users skip HLS; a standalone Verilog path is shown in tutorial slides; the hls4ml docs say the library was renamed alkaid. [S] ([arXiv 2507.04535](https://arxiv.org/abs/2507.04535), [hls4ml DA docs](https://fastmachinelearning.org/hls4ml/advanced/da.html))

DeepBurning and AutoCodeGen (from the survey)
- DeepBurning: library of RTL blocks; "each block is parametrised so that it can be time-shared both across layers and across parts of a single layer"; a generated centralised control unit and "dedicated finite state machines that dynamically control the operation of each time-shared block". RTL optimised for Xilinx. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- AutoCodeGen: RTL for Xilinx; convolvers fully unrolled inside tunable groups; FC cores "can be time-multiplexed"; local FSMs. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))

### Inferences
- Continuous range from fully parallel to a single time-shared MAC, per tool: fpgaConvNet yes (stated); FINN yes in divisor steps (deduced); hls4ml yes through the reuse factor (stated for dense layers); HPIPE per layer from 1 split upward but never shared across layers (deduced); NNgen from a minimal default up through four `par_*` axes, and its default being "not properly parallelized" suggests a serial datapath under FSM control (deduced from README wording, not confirmed in code); Haddoc2, chisel4ml and the LUT family are fully parallel only; PipeCNN and CNN2Gate scale by vector width and lane count, not down to one MAC.
- NNgen is the public pure-Verilog generator closest to "time-shared MACs with a fixed sequencer" for a single network: it emits its own FSM control, memories and DMA, with no vendor HLS. It has had no push since October 2023.
- DNNWeaver v1 is closer to a per-network sized engine driven by per-layer instructions than to a pure streaming pipeline, which is why the survey files it under single computation engines.

### Gaps
- MASE output language was not confirmed from a primary source in this session (keyword search of the paper found no explicit statement in the first hits).
- NN2FPGA, DeepHLS, DNNBuilder and chisel4ml papers were not read in full; their entries rest on snippets.
- `pushed_at` could not be obtained for hsharma35/dnnweaver2, MartaAndronic/PolyLUT, IBM/AccDNN and ptoupas/fpgaHART (GitHub API rate limit hit); a snippet says AccDNN was last touched about 868 days before the search.
- No public repository was located for NN2FPGA.

## 5. Surveys: streaming/dataflow versus single-engine/overlay, and hybrid tools

### Takeaway
The surveys treat the two styles as separate families served by separate toolflows. The 2018 ACM CSUR survey defines both, notes that fpgaConvNet's latency mode "approaches" the single-engine paradigm while staying network-specific, and FINN-R itself calls dataflow and multilayer offload "the two endpoints within a large design space". Hybrids exist (DNNExplorer, FINN-R MO, FINN v1 MLO, semi-streaming, SSR) but each mixes the two inside one network-specific design.

### Cited Findings
- "The architectures generated by the tools can be taxonomised in two main categories". Streaming: "one distinct hardware block for each layer of the target CNN ... the increased efficiency comes with long compilation times since a new bitstream has to be generated for each CNN." Listed: fpgaConvNet, DeepBurning, Haddoc2, AutoCodeGen, FINN. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- Single computation engines: "This design approach favours flexibility over customisation ... The control of the hardware and the scheduling of operations is performed by software ... each CNN corresponds to a different sequence of microinstructions ... By taking this approach to the extreme, the architecture can be configured and scaled based only on the resources of the target FPGA without targeting a specific CNN and, as a result, after a single compilation, the same bitstream can target many CNNs". Drawbacks: "inefficiencies are introduced due to control mechanisms that resemble those of a processor" and "high variability in the achieved performance across CNNs". Listed: Angel-Eye, ALAMO, DnnWeaver, Caffeine, FP-DNN, Snowflake, SysArrayAccel. [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- Within the single-engine class the survey separates CNN-independent engines (Angel-Eye: "the hardware design is configured and scaled based only on the available resources of the target device and hence is CNN-independent"; Snowflake likewise) from engines customised to the input CNN (ALAMO, DnnWeaver, Caffeine). [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- Portability ranking: "the highest degree of portability has been demonstrated by DnnWeaver"; "Haddoc2 generates RTL which targets both Intel and Xilinx devices". [E] ([arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- Boutros, Arora, Betz (2024): styles range "from model-specific dataflow styles to software-programmable overlay styles"; streaming layer-pipelined toolflows named are "HPIPE, fpgaConvNet, DNNBuilder, and FINN"; with an overlay, compiling a new model is "a fast software compile (seconds) to create a new sequence of overlay instructions instead of a long FPGA hardware compile (hours) to create a new bitstream". The paper presents HPIPE and the NPU overlay as two separate examples and says it is not a comprehensive toolflow survey. [E] ([arXiv 2404.10076](https://arxiv.org/abs/2404.10076))
- H2PIPE restates the dichotomy: a "Processing Element (PE) based architecture ... one or more general-purpose convolution units that are sufficiently flexible to process any layer" versus "a dataflow style architecture, which assigns layer-specialized processing elements to all layers". [E] ([arXiv 2408.09209](https://arxiv.org/abs/2408.09209))
- A 2026 co-design survey (Peter et al.) places FINN, hls4ml and Vitis AI on a per-model versus overlay spectrum and notes TVM/VTA as an overlay whose template can be resynthesised. [E, few lines] ([arXiv 2608.21657](https://arxiv.org/abs/2608.21657))
- Li (2025) reviews dataflow and tiling strategies with case studies FINN, FINN-R, FlightLLM and SSR, and lists "hybrid dataflows" as a research direction. [E, few lines] ([arXiv 2505.08992](https://arxiv.org/abs/2505.08992))

Hybrid tools
- DNNExplorer (ICCAD 2020): the first SP layers run on dedicated pipeline stages and the remaining layers on one generic unit used recurrently; "The key component of the generic structure is the callable MAC array"; "A controller module is included for the data and instructions transfer and management"; parameters CPF and KPF per stage and CPF_g x KPF_g for the generic array; DSE by particle swarm over the split point and resource split; targets ZC706, KU115, VU9P; up to 4.2x throughput over DNNBuilder on a 38-conv-layer network. The paper does not name an output format, and does not say the generic unit can run another network without resynthesis. [W] ([arXiv 2008.12745](https://arxiv.org/abs/2008.12745))
- HybridDNN (DAC 2020): "generate high-performance instruction-based DNN accelerator designs"; HLS templates are finalised into synthesizable C; a compiler generates "executable instructions for running the generated accelerators"; hybrid Spatial/Winograd processing engine; VU9P and PYNQ-Z1. [E] ([arXiv 2004.03804](https://arxiv.org/abs/2004.03804))
- FINN-R Multilayer Offload: see section 6.
- Semi-streaming architecture (2020): "layer-specialized configurable engines are used for network realization", five engines for 8-bit MobileNetV2, positioned between streaming and single-engine designs. [E, abstract lines] ([arXiv 2006.08759](https://arxiv.org/abs/2006.08759))
- SSR, "Spatial Sequential Hybrid Architecture for Latency Throughput Tradeoff in Transformer Acceleration" (Versal). [S, title only] ([arXiv 2401.10417](https://arxiv.org/abs/2401.10417))
- f-CNNx: several CNNs on one FPGA, but as one dedicated streaming engine per CNN plus a memory scheduler, fixed at compile time. [E] ([arXiv 1805.10174](https://arxiv.org/abs/1805.10174))

### Inferences
- None of the surveys read describes a toolflow that offers both styles as alternative outputs; they classify each tool in one class. This is an absence in the excerpts read (keyword search for "hybrid", "both", "overlay"), not a statement made by the surveys.
- DNNExplorer's generic part is sized for one network and one FPGA by the DSE, so it is a hybrid single design, not an overlay for a family of networks. Deduced from the resource-allocation vector; the paper is silent on reuse.

### Gaps
- The surveys of 2025 and 2026 (arXiv 2505.13461, 2603.08740) were seen only as search snippets and not read.
- DNNBuilder and f-CNNx architectural sections were not read in full.

## 6. Direct answer: is there a tool that emits both a per-network dataflow circuit and a programmable overlay from one description, or a three-mode generator?

### Takeaway
No tool found does exactly this. The closest is FINN-R (2018), whose single front end and IR feed two back ends, a tailored dataflow architecture (DF) and a multilayer offload architecture (MO) driven by a generated run-time schedule; but the MO is chosen and sized for the given network and nothing read says one MO bitstream serves several networks. No published generator was found offering the three modes "fully parallel", "time-shared MACs with a fixed sequencer" and "command-table-driven programmable engine sized for a family of networks" from one description.

### Cited Findings
- FINN-R section title: "Full Inference Accelerator Architecture: Dataflow and Multilayer Offload". DF: "One streaming compute engine is instantiated per layer". MO: "beneficial when the minimal footprint of the fully unrolled DF architecture exceeds the target device capabilities"; "The cost of the DF implementation is the sum across all implemented layers, while the cost of the MO architecture is defined by the maximum across the scheduled layers". [E] ([arXiv 1809.04570](https://arxiv.org/abs/1809.04570))
- "Given the choices, the tool then customizes the hardware accelerator, either DF or MO style, to meet the constraints." "The key functionality in the tool for the MO is the generation of the runtime schedule that sequences the compute onto the hardware engines, and for DF, the calculation of the folding factors". Passes: "FPGA Dataflow Architecture Generation. Generates a synthesizable DF implementation ... Finally, the corresponding HLS code is generated." and "FPGA Multilayer Offload Schedule Generation. Generates an execution schedule targeting a given MO implementation". [E] ([arXiv 1809.04570](https://arxiv.org/abs/1809.04570))
- In MO the blocks are parameterised at run time: "For a multilayer offload that executes many different layers on top of the same hardware components, the parameterization happens at run-time, therefore the overhead is larger with 1050 LUTs and 15 DSPs" per sliding window unit, against 426 LUTs and 0 DSPs in DF. [E] ([arXiv 1809.04570](https://arxiv.org/abs/1809.04570))
- Algorithm 1 defaults to MO and adopts DF only if the minimal DF fits: "candidate := MO; /* default to a multilayer offload */". FINN-R calls DF and MO "the two endpoints within a large design space of potential architectures that could be worth a more thorough investigation". Reported results include MO on Ultra96 and PYNQ-Z1 for the larger networks, and "performance estimations for the MO still differ from actual implementations". [E] ([arXiv 1809.04570](https://arxiv.org/abs/1809.04570))
- Current FINN (v1.0.0-alpha, 2026-09-06) reintroduces "Multi-Layer Offload (MLO) with FINNLoop", one hardware instance time-shared across repeated structures; the loop body is a sub-graph "separated out into a FINN-ONNX model of its own". [W][D] ([discussion 1689](https://github.com/Xilinx/finn/discussions/1689), [finn_loop.py](https://github.com/Xilinx/finn/blob/main/src/finn/custom_op/fpgadataflow/rtl/finn_loop.py))
- fpgaConvNet: fully parallel to single time-shared MAC by folding, plus weights reloading with "a single flexible reference architecture ... operating in different modes", still customised to the target network. [F][E] ([arXiv 1711.08740](https://arxiv.org/abs/1711.08740), [arXiv 1803.05900](https://arxiv.org/abs/1803.05900))
- DNNExplorer: pipeline front plus one generic MAC array in the same design. [W] ([arXiv 2008.12745](https://arxiv.org/abs/2008.12745))
- A web search for a unified generator of both styles returned only overlay generators (DLA, AutoCompiler, OverGen, a 2026 "bottom-up overlay generation" paper) and no tool emitting both. [S] ([DLA, arXiv 1807.06434](https://arxiv.org/abs/1807.06434), [OverGen](https://www.researchgate.net/publication/365121379_OverGen_Improving_FPGA_Usability_through_Domain-specific_Overlay_Generation), [arXiv 2611.25293](https://arxiv.org/abs/2611.25293))

### Inferences
- Mapping of existing tools onto the three modes (deduced from the findings above):
  - Mode 1 (fully parallel) and mode 2 (time-shared MACs, fixed sequencer) from one description: fpgaConvNet (coarse/fine folding), FINN (PE/SIMD), hls4ml (reuse factor), NNgen (`par_*` attributes).
  - Mode 2 extended to sharing hardware across layers of the same network: FINN-R MO, FINN v1 MLO/FINNLoop, fpgaConvNet weights reloading, DeepBurning, DNNExplorer's generic part.
  - Mode 3 (programmable engine reused across networks without resynthesis): only overlay tools (Angel-Eye, Snowflake, HybridDNN, DLA, NPU), which have no dataflow output.
  - All three from one description: none found.
- FINN-R is the only tool found where the same network description can come out as either a dataflow circuit or an offload engine with a run-time schedule. Whether its MO hardware can run a second network unchanged was not found in the text read; the run-time parameterisation of the blocks makes it plausible within the limits of the instantiated engines, but that is a deduction.
- The absence of a three-mode generator is a negative result from a limited search (about 40 tool calls, English sources), so it supports "none found", not "none exists".

### Gaps
- FINN-R's MO back end was not located in the current FINN code base apart from the new MLO; whether the 2018 MO code was ever released was not checked.
- Commercial flows (Intel FPGA AI Suite, MATLAB Deep Learning HDL Toolbox, Vitis AI) were out of scope here and not examined for dual output.
- Non-English literature and patents were not searched.

### Comparison table

Maintenance column uses GitHub `pushed_at` on 2026-12-03 where available. "Sharing mechanism" is the knob that trades multipliers for throughput.

| Tool | Form | Output language | HLS or vendor dependency | Multiplier sharing mechanism | FPGA targets | Maintenance status | Source URL |
|---|---|---|---|---|---|---|---|
| FINN (AMD) | Dataflow; MLO loop for repeated blocks since v1.0.0-alpha | HLS C++ (finn-hlslib) and SystemVerilog/Verilog (finn-rtllib), stitched in Vivado IPI | Vitis HLS for `_hls` layers; Vivado/Vitis 2024.2; RTL MVU built on DSP48/DSP58 | PE and SIMD per layer, from 1x1 (maximum folding) to full unroll, divisor steps; `target_fps` auto-folding | AMD only: Zynq US+, Alveo, Versal | Active; v1.0.0-alpha 2026-09-06 (pre-release), v0.10.1 2024-07-08; pushed 2026-12-02 | https://github.com/Xilinx/finn |
| FINN-R (2018 paper) | Both back ends: dataflow (DF) and multilayer offload (MO) with run-time schedule | Vivado HLS C++ | Vivado HLS | P, Q, M factors for DF; schedule over shared engines for MO | Zynq (PYNQ-Z1, Ultra96), AWS F1 | Superseded by the FINN compiler | https://arxiv.org/abs/1809.04570 |
| FINN+ (Paderborn fork) | Dataflow | Same as FINN | Same as FINN | Same as FINN, with automatic folding | AMD, incl. multi-FPGA | Active; pushed 2026-12-03 | https://github.com/eki-project/finn-plus |
| fpgaConvNet (HLS) | Dataflow (SDF); weights-reloading mode shares one datapath within a network | Vivado HLS C++ | Vivado HLS 2019.1/2019.2 | Coarse and fine folding, fully parallel down to one time-shared MAC; partitioning with reconfiguration | Xilinx Zynq, ZCU, Alveo | No push since 2024-11-07 | https://github.com/AlexMontgomerie/fpgaconvnet-hls |
| fpgaConvNet Chisel backend (SMOF etc.) | Dataflow | RTL from Chisel (per papers) | Not public; Xilinx boards in papers | Same folding model | ZCU102, U200, VCU1525 | Generator repo not public (404) | https://arxiv.org/abs/2403.18921 |
| fpgaHART | Dataflow (SDF), 3D CNN | Vitis HLS C++ | Vitis HLS, Vivado 2021.2 | Coarse and fine folding | Xilinx | Unknown (paper 2023) | https://arxiv.org/abs/2305.19896 |
| f-CNNx | Dataflow, one engine per CNN plus scheduler | Vivado HLS C++ | Vivado HLS | Folding per engine; static schedule of memory bandwidth | Xilinx Zynq | Paper 2018, no public code found | https://arxiv.org/abs/1805.10174 |
| HPIPE / HPIPE NX / H2PIPE | Dataflow, layer-pipelined, sparse | Verilog plus .mem files | No HLS; architecture tuned to Intel DSP chains, AI tensor blocks, HBM | `n_channel_splits` per layer raised until a DSP target; no cross-layer sharing | Intel Stratix 10 GX 2800, Stratix 10 NX | Papers 2020 to 2024; no public repo found | https://arxiv.org/abs/2007.10451 |
| DNNBuilder / AccDNN | Dataflow, layer pipeline | Verilog RTL templates | No HLS (per snippets); Xilinx flow | CPF and KPF per layer | XC7Z045, KU115 | Reported inactive (snippet) | https://github.com/IBM/AccDNN |
| DNNExplorer | Hybrid: pipeline front plus generic MAC array | Not stated in paper | Not stated | CPF/KPF per stage, CPF_g x KPF_g generic array, split point SP | ZC706, KU115, VU9P | Paper 2020; code availability not stated | https://arxiv.org/abs/2008.12745 |
| HybridDNN | Overlay (instruction based) | HLS C | Vivado HLS | Parallel factors of the PE; Winograd mode | VU9P, PYNQ-Z1 | Paper 2020 | https://arxiv.org/abs/2004.03804 |
| DNNWeaver v1 / v2 | Template engine sized per network (survey: single computation engine) | Verilog | No HLS; v2 uses Vivado 2018.2 | Number of PUs and PEs per PU | Zynq XC7Z020, Stratix V, Arria 10 | v2 copyright 2018; date not obtained | https://github.com/hsharma35/dnnweaver2 |
| Haddoc2 | Dataflow, direct hardware mapping | VHDL-2008 | None (Quartus or Vivado for synthesis) | None: fully unrolled only, constant multipliers in logic | Device independent; Cyclone V shown | No push since 2020-06-17 | https://github.com/DreamIP/haddoc2 |
| NNgen | Per-network engine with FSM control | Verilog and IP-XACT via Veriloggen | No vendor HLS; own Python HLS | `par_ich`, `par_och`, `par_col`, `par_row` per operator | Vendor neutral RTL with AXI4 | No push since 2023-10-17 | https://github.com/NNgen/nngen |
| chisel4ml | Dataflow, direct logic | Chisel to FIRRTL / SystemVerilog | No HLS; needs JVM, firtool or Verilator | None in direct-logic mode (fully parallel) | Vendor neutral; evaluated with Xilinx tools | Last push 2025-01-22 | https://github.com/cs-jsi/chisel4ml |
| LogicNets | LUT network, fully unrolled | Verilog netlist | Vivado for synthesis | None | AMD | No push since 2024-06-12 | https://github.com/Xilinx/logicnets |
| PolyLUT | LUT network | Verilog (ROM per L-LUT) | Vivado | None | AMD | Date not obtained | https://github.com/MartaAndronic/PolyLUT |
| NeuraLUT / NeuraLUT-Assemble | LUT network | Verilog RTL | Vivado 2020.1 | None | AMD | Last push 2025-08-20 | https://github.com/MartaAndronic/NeuraLUT |
| NN2FPGA | Dataflow | HLS C++ | Vitis HLS | Per-layer allocation by binary integer programming | Xilinx | TCAD paper (DOI 2024); repo not located | https://iris.polito.it/retrieve/handle/11583/2994852/769057 |
| hls4ml (brief) | Dataflow | HLS C++ (several backends) | Vendor HLS | Reuse factor R (R=1 fully parallel) | AMD, Intel and others via backends | Active; pushed 2026-12-03 | https://github.com/fastmachinelearning/hls4ml |
| da4ml / alkaid | Dataflow kernels | HLS C++ or direct Verilog | Optional | Distributed arithmetic (adders instead of multipliers) | Vendor neutral RTL path | Active per 2025 sources (snippets) | https://arxiv.org/abs/2507.04535 |
| DeepHLS | Dataflow via HLS | Flat C for HLS | HLS tool | Not found | Not found | Paper 2020 | https://www.es.mdh.se/hero/?p=970 |
| PipeCNN | Pipelined OpenCL kernels, one engine reused across layers | OpenCL | Intel OpenCL SDK 20.1, Xilinx Vitis 2020.1 | `VEC_SIZE`, `LANE_NUM`, `CONV_GP_SIZE_X` | Arria 10, Stratix V, U50, ZCU102, ZC706 | No push since 2022-02-14 | https://github.com/doonny/PipeCNN |
| CNN2Gate | Same architecture as PipeCNN | OpenCL | Intel OpenCL | PipeCNN parameters chosen by RL agent | Intel Cyclone V, Arria 10 | Paper 2020 | https://arxiv.org/abs/2004.04641 |
| Caffeinated FPGAs | Layer kernels inside Caffe | OpenCL / HLS C++ | Xilinx SDAccel 2016.3 | Not a generator knob | Xilinx | No push since 2017-12-20 | https://github.com/dicecco1/fpga_caffe |
| MASE | Dataflow compiler (LLM focus) | Not confirmed here | Not confirmed here | Not confirmed here | Not confirmed here | Active; pushed 2026-09-17 | https://github.com/DeepWok/mase |
| DeepBurning | Streaming with time-shared blocks | RTL | Xilinx-optimised RTL | Blocks time-shared across layers under generated FSMs | Zynq | Paper 2016 (via survey) | https://arxiv.org/abs/1803.05900 |
