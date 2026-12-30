"""Writes the top of an NPU: module npu, with only the blocks the networks use.

The NPU is assembled by the compiler, not by `generate`: npu_compiler.py
decides which blocks exist (conv1D window, padding, per-position bias,
variable shift, ReLU, leaky ReLU and clip, the table of each curve, sparse
form) and this file writes a top that instantiates only those, from
hardware/modules/. Every number is fixed here; the top has no parameters.

npu_v(npu, fixa) returns the Verilog. npu is the dict of compila_npu.dimensiona.
fixa, for an NPU with the network fixed in memory (npu_fixed.py), is {"dir": the folder of npu.v
relative to its circuit's project ("." for the project's own folder),
"n_inputs": inputs}: the memories start with the .hex files next to npu.v
(comandos.hex, pesos.hex or one pesos_K.hex per bank, vies.hex) and the number of inputs is a
constant.

With npu["RICE"] (compress_weights) the weight memory is a decoder of the
Rice-coded weights (hardware/modules/npu/compress_weights/, from pesos_rice.hex
and rice_camadas.hex), and the NPU waits for it: the address generator and
the MAC lanes run on run & w_ok, so the next weight is there when they move.
"""
import math

from . import curves

LINHA = "// " + "=" * 72 + " //"


def endereco(palavras):
    """the bits of an address into a memory of `palavras` words, which need not be a power of 2"""
    return max(1, (palavras - 1).bit_length())


# the width of a Cyclone V M10K block at each depth, simple dual port: 256 x 40 down to 8K x 1
M10K = {256: 40, 512: 20, 1024: 10, 2048: 5, 4096: 2, 8192: 1}


def pot2(n):
    """the smallest power of 2 not below n, never below 2"""
    return max(2, 1 << (n - 1).bit_length())


def blocos_m10k(prof, largura):
    """the M10K of a memory `prof` words deep (a power of 2) and `largura` bits wide. Deeper than 8K,
    the 8K x 1 blocks Quartus chose for 16384 x 20 (40 M10K, results/quartus_por_bloco.md, branch
    quartus-area)"""
    prof = pot2(prof)
    if prof > 8192:
        return prof // 8192 * largura
    return -(-largura // M10K[max(256, prof)])


def bancos(palavras, largura, fundo=0):
    """the depth of each bank of the weight memory, every one a power of 2.
    Left free, Quartus builds a ROM from the deepest blocks: tile_cnn, 10944 x 20, went into 8K x 1
    blocks, 30 M10K where 22 fit (Quartus Prime Lite 25.1, branch quartus-npu), and rounded up to
    16384 words it took 40. In banks of power-of-2 depth, each bank fills its blocks. The banks have
    `fundo` words (block_depth), the last one rounded up; with fundo = 0, the bank depth that takes
    the fewest M10K and, of those, the fewest banks (tile_cnn: 5 x 2048 + 1024, 22 M10K by the count
    of M10K). Up to 512 words, a single memory of the exact size, as before: small, and Yosys builds
    some of those in logic anyway."""
    if palavras <= 512:
        return [palavras]

    def divide(b):
        cheios, resto = divmod(palavras, b)
        return [b] * cheios + ([pot2(resto)] if resto else [])

    if fundo:
        return divide(fundo) if fundo < palavras else [pot2(palavras)]
    opcoes = [divide(b) for b in sorted(M10K) if 512 <= b < palavras] + [[pot2(palavras)]]
    return min(opcoes, key=lambda p: (sum(blocos_m10k(d, largura) for d in p), len(p)))


def bancos_pesos(npu):
    """bancos() for the weight memory of an NPU (the dict of npu_compiler.dimensiona)"""
    return bancos(npu["WMAX"], npu["NM"] * campos(npu)["PW"], npu.get("BLOCK_DEPTH") or 0)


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
    f["CLB"] = npu.get("NCLIP", 0).bit_length()
    f["LKB"] = npu.get("LEAK", 0).bit_length()
    f["CVB"] = npu.get("NCURVE", 0).bit_length()
    f["CB"] = 2 * kb + f["OB"] + f["DB"] + f["RB"] + f["CLB"] + f["LKB"] + f["CVB"] + 1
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


def pesos_em_bancos(prof, nm, pw, pb, arq):
    """the weight memory in the banks of bancos(): bank k holds the words from k * prof[0] on, from
    pesos_k.hex. The high bits of the address choose the bank; the bank of the word being read is kept
    one cycle, like the read itself, to choose the output"""
    largura, n = nm * pw, len(prof)
    topo = prof[0].bit_length() - 1          # the address bits inside a full bank
    sb = pb - topo                           # the bits of the bank number
    cheios = prof.count(prof[0])
    partes = ("%d x %d" % (cheios, prof[0]) if cheios > 1 else "%d" % prof[0]) \
        + ("" if cheios == n else " + %d" % prof[-1])
    faixa = lambda b: "[%d:0]" % (b - 1) if b > 1 else ""
    v = ["// Weight memory in %d banks, %s words, each filling its memory" % (n, partes),
         "// blocks (siena/npu_writer.py, bancos)"]
    v += [fio(largura, "w_b%d" % k) for k in range(n)]
    v += ["    reg  %8s w_bank;" % faixa(sb), "    reg  %8s w_mux;" % faixa(largura), ""]
    for k, d in enumerate(prof):
        ab = d.bit_length() - 1
        v += instancia("ram", "u_weights_b%d" % k, [("WIDTH", pw), ("LANES", nm), ("DEPTH", d),
                                                    ("INIT_FILE", arq("pesos_%d.hex" % k))],
                       [("clk", "clk"), ("we", "we_w & {%d{cfg_word[%d:%d] == %d'd%d}}" % (nm, pb - 1, topo, sb, k)),
                        ("waddr", "cfg_word[%d:0]" % (ab - 1)), ("wdata", "{%d{cfg_data[%d:0]}}" % (nm, pw - 1)),
                        ("raddr", "pp[%d:0]" % (ab - 1)), ("rdata", "w_b%d" % k)])
    v += ["    always @(posedge clk) w_bank <= pp[%d:%d];" % (pb - 1, topo), "",
          "    always @(*) begin", "        case (w_bank)"]
    v += ["            %d'd%d: w_mux = w_b%d;" % (sb, k, k) for k in range(n - 1)]
    v += ["            default: w_mux = w_b%d;" % (n - 1), "        endcase", "    end", "",
          "    assign w = w_mux;", ""]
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
                               ("leaky ReLU", npu.get("LEAK")), ("clip", npu.get("NCLIP")),
                               ("sparse form", esparsa)) if tem] \
        + ["%s table" % c["funcao"] for c in npu.get("CURVES", [])]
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
         "//              Modules and memory formats: hardware/modules/npu/ and",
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
    ativa = f["CLB"] or f["LKB"] or f["CVB"]  # npu_act after requant
    # requant saturates at ib, npu_act at XB: a leaky shift takes the value before it saturates, and a curve
    # needs every value past its table to stay past it (curve.v)
    curvas = [curves.hardware(c) for c in npu.get("CURVES", [])]
    ib = max([xb + npu.get("LEAK", 0)] + [h["IXB"] + h["D"] + 2 for h in curvas])
    if f["CLB"]:
        v += [fio(f["CLB"], "clip_sel")]
    if f["LKB"]:
        v += [fio(f["LKB"], "leak")]
    if f["CVB"]:
        v += [fio(f["CVB"], "curve_sel"),
              fio(len(curvas) * nm * xb, "y_curve") + "         // the curves: u_curve_i at [i*NM*XB +: NM*XB]"]
    if ativa:
        v += [fio(nm * ib, "wide") + "            // requant's output, before npu_act"]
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
    o += f["DB"] + f["RB"]
    if f["CLB"]:
        v.append("    assign clip_sel   = cmd[%d:%d];" % (o + f["CLB"] - 1, o))
    if f["LKB"]:
        v.append("    assign leak       = cmd[%d:%d];" % (o + f["CLB"] + f["LKB"] - 1, o + f["CLB"]))
    if f["CVB"]:
        o2 = o + f["CLB"] + f["LKB"]
        v.append("    assign curve_sel  = %s;"
                 % ("cmd[%d:%d]" % (o2 + f["CVB"] - 1, o2) if f["CVB"] > 1 else "cmd[%d]" % o2))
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
    elif len(bancos_pesos(npu)) == 1:
        v += instancia("ram", "u_weights", [("WIDTH", f["PW"]), ("LANES", nm), ("DEPTH", bancos_pesos(npu)[0]),
                                            ("INIT_FILE", arq("pesos.hex"))],
                       [("clk", "clk"), ("we", "we_w"), ("waddr", "cfg_word[%d:0]" % (pb - 1)),
                        ("wdata", "{%d{cfg_data[%d:0]}}" % (nm, f["PW"] - 1)), ("raddr", "pp"), ("rdata", "w")])
    else:
        v += pesos_em_bancos(bancos_pesos(npu), nm, f["PW"], pb, arq)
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
    v += instancia("requant_bank", "u_requant", [("NM", nm), ("AB", ab), ("YB", ib if ativa else xb),
                                                 ("SB", max(1, npu["SB"])), ("SHIFT_MIN", npu["SHIFT_MIN"])],
                   [("acc", "acc"), ("bias", "bias"), ("shift", "shift"), ("relu_en", "relu_en"),
                    ("y", "wide" if ativa else "sat")])
    for i, h in enumerate(curvas):
        v += instancia("npu_curve", "u_curve_%d" % i,
                       [("NM", nm), ("IB", ib), ("XB", xb)]
                       + [(k, h[k]) for k in ("IXB", "D", "TW", "TOP", "MIRROR", "TABLE")],
                       [("y_in", "wide"), ("y", "y_curve[%d:%d]" % ((i + 1) * nm * xb - 1, i * nm * xb))])
    if ativa:
        nc = max(1, npu["NCLIP"])
        tabela = lambda k: "%d'h%x" % (nc * xb, sum((par[k] & ((1 << xb) - 1)) << (i * xb)   # noqa: E731
                                                    for i, par in enumerate(npu["CLIPS"])))
        v += instancia("npu_act", "u_act_fn", [("NM", nm), ("XB", xb), ("IB", ib), ("LB", max(1, f["LKB"])),
                                               ("CB", max(1, f["CLB"])), ("NC", nc), ("LO", tabela(0)),
                                               ("HI", tabela(1))]
                       + ([("NV", len(curvas)), ("VB", f["CVB"])] if curvas else []),
                       [("y_in", "wide"), ("leak", "leak" if f["LKB"] else "1'b0"),
                        ("clip", "clip_sel" if f["CLB"] else "1'b0")]
                       + ([("curve", "curve_sel"), ("y_curve", "y_curve")] if curvas else []) + [("y", "sat")])
    v += instancia("npu_out", "u_out", [("NM", nm), ("XB", xb)],
                   [("clk", "clk"), ("rst", "rst"), ("sum_done", "sum_done"), ("last_layer", "last_layer"),
                    ("sat", "sat"), ("y_valid", "y_valid"), ("y_data", "y_data")])
    v += ["endmodule", ""]
    return "\n".join(v)
