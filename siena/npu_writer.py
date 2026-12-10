"""Writes the top of an NPU: module npu, with only the blocks the networks use.

The NPU is assembled by the compiler, not by `generate`: npu_compiler.py
decides which blocks exist (conv1D window, padding, per-position bias,
variable shift, ReLU, sparse form) and this file writes a top that
instantiates only those, from hardware/modules/. Every number is fixed here;
the top has no parameters.

npu_v(npu, fixa) returns the Verilog. npu is the dict of compila_npu.dimensiona.
fixa, for an NPU with the network fixed in memory (npu_fixed.py), is {"dir": the folder of npu.v
relative to its circuit's project ("." for the project's own folder),
"n_inputs": inputs}: the memories start with the .hex files next to npu.v
(comandos.hex, pesos.hex, vies.hex) and the number of inputs is a constant.

With npu["RICE"] (compress_weights) the weight memory is a decoder of the
Rice-coded weights (hardware/modules/mem/weights_rice*.v, from pesos_rice.hex
and rice_camadas.hex), and the NPU waits for it: the address generator and
the MAC lanes run on run & w_ok, so the next weight is there when they move.
"""
import math

LINHA = "// " + "=" * 72 + " //"


def endereco(palavras):
    """the bits of an address into a memory of `palavras` words, which need not be a power of 2"""
    return max(1, (palavras - 1).bit_length())


def campos(npu):
    """the widths of the NPU and the place of each field in a command"""
    kb = int(math.log2(npu["AMAX"]))
    f = {"KB": kb,
         "PB": endereco(npu["WMAX"]),
         "VB": endereco(npu["BMAX"]),
         "LB": endereco(npu["LMAX"])}
    conv, pad, posb = npu["HAS_CONV"], npu["HAS_CONV"] and npu["HAS_PAD"], npu["HAS_CONV"] and npu["HAS_POS_BIAS"]
    f["EB"] = 2 * kb + 1 if pad else 0
    f["UB"] = 1 if posb else 0
    f["OB"] = 2 * kb + f["EB"] + f["UB"] if conv else 0
    f["DB"] = npu["SB"]
    f["RB"] = 1 if npu["HAS_RELU"] else 0
    f["CB"] = 2 * kb + f["OB"] + f["DB"] + f["RB"] + 1
    f["BB"] = kb + 1 if pad else kb
    f["PW"] = npu["WB"] + kb + 1 if npu["SPARSE"] else npu["WB"]
    return f


def fio(largura, nome):
    """a wire declaration, aligned"""
    faixa = "[%d:0]" % (largura - 1) if largura > 1 else ""
    return "    wire %8s %s;" % (faixa, nome)


def instancia(modulo, nome, parametros, portas):
    """a module instance, one parameter and one connection per line"""
    v = ["    %s #(" % modulo if parametros else "    %s %s (" % (modulo, nome)]
    if parametros:
        v += ["        .%s(%s)%s" % (p, val, "," if i < len(parametros) - 1 else "")
              for i, (p, val) in enumerate(parametros)]
        v.append("    ) %s (" % nome)
    v += ["        .%s(%s)%s" % (p, val, "," if i < len(portas) - 1 else "") for i, (p, val) in enumerate(portas)]
    v += ["    );", ""]
    return v


def npu_v(npu, fixa=None):
    f = campos(npu)
    kb, pb, vb, lb, cb = f["KB"], f["PB"], f["VB"], f["LB"], f["CB"]
    xb, wb, ab, nm = npu["XB"], npu["WB"], npu["AB"], npu["NM"]
    conv, pad = npu["HAS_CONV"], npu["HAS_CONV"] and npu["HAS_PAD"]
    posb, esparsa = npu["HAS_CONV"] and npu["HAS_POS_BIAS"], npu["SPARSE"]
    var = npu["SB"] > 0
    rice = npu.get("RICE") if fixa else None
    run = "run_g" if rice else "run"
    junto = "" if not fixa or fixa["dir"] in ("", ".") else fixa["dir"] + "/"
    arq = (lambda nome: '"%s%s"' % (junto, nome)) if fixa else (lambda nome: '""')

    blocos = [b for b, tem in (("conv1D window", conv), ("padding", pad), ("per-position bias", posb),
                               ("variable shift", var), ("ReLU", npu["HAS_RELU"]),
                               ("sparse form", esparsa)) if tem]
    v = ["`timescale 1ns / 1ps", LINHA,
         "// Module Name: npu",
         "// Description: Written by siena/npu_writer.py: do not edit.",
         "//              NPU with %d MAC%s, %d-bit activations, %d-bit weights, %d-bit"
         % (nm, "" if nm == 1 else "s", xb, wb, ab),
         "//              accumulator; up to %d activations between layers, %d weight%s,"
         % (npu["AMAX"], npu["WMAX"], "s" if rice else " words"),
         "//              %d bias words, %d layers. Blocks: %s."
         % (npu["BMAX"], npu["LMAX"], ", ".join(blocos) or "none")]
    if rice:
        v += ["//              The weights are Rice-coded, %d words of %d bits, decoded %d bit%s"
              % (rice["words"], rice["WW"], rice["CH"], "" if rice["CH"] == 1 else "s"),
              "//              per cycle; the NPU waits for each one (siena/rice.py)."]
    v += [
         "//              %s" % ("Network fixed in memory (the .hex files next to this file); the load port is unused."
                                 if fixa else "The network is loaded through the cfg port."),
         "//              Modules and memory formats: hardware/modules/core/npu_*.v and",
         "//              siena/npu_compiler.py.",
         LINHA,
         "module npu (",
         "    input                  clk,",
         "    input                  rst,",
         "    input                  cfg_we,",
         "    input           [ 1:0] cfg_sel,",
         "    input           [23:0] cfg_addr,",
         "    input   %14s cfg_data," % ("[%d:0]" % (ab - 1)),
         "    input                  x_valid,",
         "    input   signed %7s x_data," % ("[%d:0]" % (xb - 1)),
         "    output                 x_ready,",
         "    output                 y_valid,",
         "    output  %14s y_data," % ("[%d:0]" % (nm * xb - 1)),
         "    output                 done",
         ");", "",
         "// Auxiliar Wires"]
    v += [fio(1, "we_cmd"), fio(nm, "we_w"), fio(nm, "we_b"), fio(1, "we_n"), fio(24, "cfg_word"),
          fio(cb, "cfg_cmd"), fio(cb, "cmd"), fio(kb, "ni_m1"), fio(kb, "ng_m1"), fio(1, "last_layer")]
    if conv:
        v += [fio(kb, "np_m1"), fio(kb, "stride")]
    if pad:
        v += [fio(kb, "pad_pre"), fio(kb + 1, "pad_end")]
    v += [fio(1, "keep_vp")]
    v += [fio(max(1, npu["SB"]), "shift"), fio(1, "relu_en")]
    v += [fio(1, "recv"), fio(1, "run"), fio(1, "load"), fio(1, "start"), fio(1, "clr_kj"), fio(1, "clr_ptr"),
          fio(lb, "layer"), fio(1, "half"), fio(kb, "cnt"), fio(kb, "inputs_m1"), fio(1, "run_end")]
    if rice:
        v += [fio(1, "run_g") + "            // run, held while the next weight is not ready", fio(1, "w_ok")]
    v += [fio(pb, "pp"), fio(kb, "rd")]
    if not esparsa:
        v += [fio(kb, "k"), fio(vb, "vp"), fio(1, "last_k"), fio(1, "pos_end")]
    else:
        v += [fio(1, "stop")]
    v += [fio(1, "last_pos")] + ([fio(f["BB"], "base")] if conv else []) + [fio(pb, "pp_first"), fio(vb, "vp_first"),
          fio(kb, "window"), fio(1, "zero_x")]
    v += [fio(nm * f["PW"], "w"), fio(nm * ab, "bias"), fio(vb, "bias_addr"), fio(xb, "a"),
          fio(1, "sum_done"), fio(nm * ab, "acc"), fio(nm * xb, "sat"), ""]

    # the command, field by field
    v += ["// Command fields",
          "    assign ni_m1      = cmd[%d:0];" % (kb - 1),
          "    assign ng_m1      = cmd[%d:%d];" % (2 * kb - 1, kb),
          "    assign last_layer = cmd[%d];" % (cb - 1)]
    if conv:
        v += ["    assign np_m1      = cmd[%d:%d];" % (3 * kb - 1, 2 * kb),
              "    assign stride     = cmd[%d:%d];" % (4 * kb - 1, 3 * kb)]
    if pad:
        v += ["    assign pad_pre    = cmd[%d:%d];" % (5 * kb - 1, 4 * kb),
              "    assign pad_end    = cmd[%d:%d];" % (6 * kb, 5 * kb)]
    v.append("    assign keep_vp    = %s;" % ("cmd[%d]" % (4 * kb + f["EB"]) if posb else "1'b0"))
    o = 2 * kb + f["OB"]
    v.append("    assign shift      = %s;" % ("cmd[%d:%d]" % (o + npu["SB"] - 1, o) if var else "1'b0"))
    v.append("    assign relu_en    = %s;" % ("cmd[%d]" % (o + f["DB"]) if npu["HAS_RELU"] else "1'b0"))
    v.append("    assign cfg_cmd    = %s;" % ("cfg_data[%d:0]" % (cb - 1) if cb <= ab
                                          else "{%d'd0, cfg_data}" % (cb - ab)))

    # what the absent blocks would give
    v += ["", "// Absent blocks"]
    if not conv:
        v += ["    assign last_pos   = 1'b1;",
              "    assign window     = %d'd0;" % kb,
              "    assign pp_first   = %d'd0;" % pb,
              "    assign vp_first   = %d'd0;" % vb]
    if not pad:
        v += ["    assign zero_x     = 1'b0;"]
        if conv:
            v += ["    assign window     = base;"]
    if fixa:
        v += ["    assign inputs_m1  = %d'd%d;" % (kb, fixa["n_inputs"] - 1)]
    elif not conv:
        v += ["    assign inputs_m1  = ni_m1;"]
    if esparsa:
        v += ["    assign run_end    = stop;"]
    if rice:
        v += ["", "// The NPU waits for the weight decoder", "    assign run_g      = run & w_ok;"]
    v.append("")

    v += ["// Instances"]
    v += instancia("npu_cfg_dec", "u_cfg", [("NM", nm)],
                   [("cfg_we", "cfg_we"), ("cfg_sel", "cfg_sel"), ("cfg_addr", "cfg_addr"), ("we_cmd", "we_cmd"),
                    ("we_w", "we_w"), ("we_b", "we_b"), ("we_n", "we_n"), ("word", "cfg_word")])
    v += instancia("ram", "u_commands", [("WIDTH", cb), ("DEPTH", npu["LMAX"]), ("INIT_FILE", arq("comandos.hex"))],
                   [("clk", "clk"), ("we", "we_cmd"), ("waddr", "cfg_addr[%d:0]" % (lb - 1)), ("wdata", "cfg_cmd"),
                    ("raddr", "layer"), ("rdata", "cmd")])
    v += instancia("npu_fsm", "u_fsm", [("KB", kb), ("LB", lb)],
                   [("clk", "clk"), ("rst", "rst"), ("x_valid", "x_valid"), ("inputs_m1", "inputs_m1"),
                    ("run_end", "run_end"), ("last_layer", "last_layer"), ("x_ready", "x_ready"), ("recv", "recv"),
                    ("run", "run"), ("load", "load"), ("start", "start"), ("clr_kj", "clr_kj"),
                    ("clr_ptr", "clr_ptr"), ("layer", "layer"), ("half", "half"), ("cnt", "cnt"), ("done", "done")])
    if conv and not fixa:
        v += instancia("npu_ninputs", "u_ninputs", [("KB", kb)],
                       [("clk", "clk"), ("we", "we_n"), ("data", "cfg_data[%d:0]" % (kb - 1)),
                        ("inputs_m1", "inputs_m1")])
    if esparsa:
        v += instancia("npu_agu_sparse", "u_agu", [("PB", pb)],
                       [("clk", "clk"), ("rst", "rst"), ("run", "run"), ("stop", "stop"), ("clr_ptr", "clr_ptr"),
                        ("pp", "pp")])
    else:
        v += instancia("npu_agu", "u_agu", [("KB", kb), ("PB", pb), ("VB", vb)],
                       [("clk", "clk"), ("rst", "rst"), ("run", run), ("clr_kj", "clr_kj"), ("clr_ptr", "clr_ptr"),
                        ("ni_m1", "ni_m1"), ("ng_m1", "ng_m1"), ("last_pos", "last_pos"), ("keep_vp", "keep_vp"),
                        ("pp_first", "pp_first"), ("vp_first", "vp_first"), ("window", "window"), ("k", "k"),
                        ("pp", "pp"), ("vp", "vp"), ("rd", "rd"), ("last_k", "last_k"), ("pos_end", "pos_end"),
                        ("run_end", "run_end")])
    if conv:
        v += instancia("npu_window", "u_window", [("KB", kb), ("BB", f["BB"]), ("PB", pb), ("VB", vb)],
                       [("clk", "clk"), ("start", "start"), ("pos_end", "pos_end"), ("np_m1", "np_m1"),
                        ("stride", "stride"), ("pp", "pp"), ("vp", "vp"), ("last_pos", "last_pos"), ("base", "base"),
                        ("pp_first", "pp_first"), ("vp_first", "vp_first")])
    if pad:
        v += instancia("npu_pad", "u_pad", [("KB", kb)],
                       [("clk", "clk"), ("base", "base"), ("k", "k"), ("pad_pre", "pad_pre"), ("pad_end", "pad_end"),
                        ("window", "window"), ("zero_x", "zero_x")])
    profundo = [("MAX_DEPTH", npu["BLOCK_DEPTH"])] if fixa and npu.get("BLOCK_DEPTH") else []
    if rice:
        v += instancia("weights_rice_serial" if rice["CH"] == 1 else "weights_rice", "u_weights",
                       [("WB", wb), ("WW", rice["WW"]), ("DEPTH", rice["DEPTH"]), ("LN", npu["LMAX"]), ("LB", lb),
                        ("QE", rice["QE"]), ("CH", rice["CH"])] + profundo
                       + [("STREAM_FILE", arq("pesos_rice.hex")), ("TABLE_FILE", arq("rice_camadas.hex"))],
                       [("clk", "clk"), ("rst", "rst"),
                        ("restart", "start | (pos_end & ~last_pos)" if conv else "start"), ("layer", "layer"),
                        ("take", "run_g"), ("ok", "w_ok"), ("w", "w")])
    else:
        v += instancia("ram", "u_weights", [("WIDTH", f["PW"]), ("LANES", nm), ("DEPTH", npu["WMAX"]),
                                            ("INIT_FILE", arq("pesos.hex"))] + profundo,
                       [("clk", "clk"), ("we", "we_w"), ("waddr", "cfg_word[%d:0]" % (pb - 1)),
                        ("wdata", "{%d{cfg_data[%d:0]}}" % (nm, f["PW"] - 1)), ("raddr", "pp"), ("rdata", "w")])
    v += instancia("ram", "u_bias", [("WIDTH", ab), ("LANES", nm), ("DEPTH", npu["BMAX"]),
                                     ("INIT_FILE", arq("vies.hex"))],
                   [("clk", "clk"), ("we", "we_b"), ("waddr", "cfg_word[%d:0]" % (vb - 1)),
                    ("wdata", "{%d{cfg_data}}" % nm), ("raddr", "bias_addr"), ("rdata", "bias")])
    v += instancia("npu_act_mem", "u_act", [("NM", nm), ("XB", xb), ("KB", kb)],
                   [("clk", "clk"), ("start", "start"), ("recv", "recv"), ("cnt", "cnt"), ("x_data", "x_data"),
                    ("sum_done", "sum_done"), ("sat", "sat"), ("half", "half"), ("rd", "rd"), ("a", "a")])
    if esparsa:
        v += instancia("npu_lanes_sparse", "u_lanes", [("XB", xb), ("WB", wb), ("AB", ab), ("KB", kb), ("VB", vb)],
                       [("clk", "clk"), ("rst", "rst"), ("run", "run"), ("load", "load"), ("start", "start"),
                        ("ng_m1", "ng_m1"), ("w", "w"), ("a", "a"), ("acc", "acc"), ("rd", "rd"),
                        ("bias_addr", "bias_addr"), ("sum_done", "sum_done"), ("stop", "stop")])
    else:
        v += instancia("npu_lanes_full", "u_lanes",
                       [("NM", nm), ("XB", xb), ("WB", wb), ("AB", ab), ("KB", kb), ("VB", vb)],
                       [("clk", "clk"), ("rst", "rst"), ("run", run), ("k", "k"), ("last_k", "last_k"),
                        ("vp", "vp"), ("w", "w"), ("a", "a"), ("zero_x", "zero_x"), ("acc", "acc"),
                        ("bias_addr", "bias_addr"), ("sum_done", "sum_done")])
    v += instancia("requant_bank", "u_requant", [("NM", nm), ("AB", ab), ("YB", xb), ("SB", max(1, npu["SB"])),
                                                 ("SHIFT_MIN", npu["SHIFT_MIN"])],
                   [("acc", "acc"), ("bias", "bias"), ("shift", "shift"), ("relu_en", "relu_en"), ("y", "sat")])
    v += instancia("npu_out", "u_out", [("NM", nm), ("XB", xb)],
                   [("clk", "clk"), ("rst", "rst"), ("sum_done", "sum_done"), ("last_layer", "last_layer"),
                    ("sat", "sat"), ("y_valid", "y_valid"), ("y_data", "y_data")])
    v += ["endmodule", ""]
    return "\n".join(v)
