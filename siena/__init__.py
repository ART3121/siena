"""SIENA: Synthesis of Inference Engines for Neural Acceleration.

Generates the accelerator of a neural network in fixed point, checks it bit
for bit in simulation and measures its area. Two architectures:

  npu        one set of MACs runs every layer, driven by one command per
             layer: npu_compiler.py (sizing, commands, the loadable NPU),
             npu_writer.py (its top), npu_fixed.py (the network fixed in
             memory), npu_sapho.py (the NPU on the link of a SAPHO processor)
  dataflow   one block of hardware per layer: dataflow_handshake.py (the
             input waits, sized by multipliers), dataflow_stream.py (one
             sample every K cycles, sized by the rate)
The command line is siena.cli; the configuration of a target, siena.toml, is
described in siena.config.
"""
__version__ = "0.1.0"
