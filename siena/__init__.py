"""SIENA: Synthesis of Inference Engines for Neural Acceleration.

Generates the hardware of a neural network in fixed point (a dedicated
circuit, an NPU for a family of networks, or a SAPHO processor with or without
an NPU on its link), checks it bit for bit in simulation and measures its area.
The command line is siena.cli; the configuration of a target, siena.toml, is
described in siena.config.
"""
__version__ = "0.1.0"
