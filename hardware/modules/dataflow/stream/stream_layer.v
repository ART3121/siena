`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: stream_layer
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: A layer that takes one sample every E cycles, with no
//              ready: for trigger, where the samples come at a fixed rate
//              and cannot wait. The layer computes NJ dot products (jobs) of
//              NK terms each:
//                y[q] = sat(relu((bias[q] + sum of w[q][t] * xp[OFF(q) + t]) >>> SHIFT))
//              (with LEAK and CLIP, if given, around relu and sat, or a
//              curve in their place: see requant), where xp is the input
//              with PADL zeros before it and zeros after. A dense layer has one job per output and OFF = 0; a
//              conv1D has one job per position and filter, OFF the start of
//              the position's window, and the weights of a filter repeated
//              at every position. The arithmetic is that of
//              siena/reference.py, bit for bit.
//
//              NM lanes of NP products per cycle: in group g, lane m does
//              job g * NM + m, in NC = ceil(NK / NP) cycles. There are
//              NG = ceil(NJ / NM) groups, so a sample takes E = NC * NG
//              cycles, and the samples must come at least E cycles apart.
//              The layer works on a sample while the next layers work on
//              the ones before: the whole network takes one sample every E
//              cycles of its slowest layer.
//
//              Timing: in_valid in cycle t stores x; out_valid is 1 for one
//              cycle, in t + E + L + 4 (L = clog2(NP), the levels of the
//              adder tree), with y. Stages, from the cycle that shows e:
//                S0      stream_seq shows e on the weight memory and on
//                        stream_sel
//                S1      the weights and the lane inputs reach mac_tree
//                S2+L    the sum of the cycle reaches the accumulator; the
//                        bias memory reads the group's biases
//                S3+L    requant_bank turns the sums into outputs, and
//                        stream_out stores them
//
//              Memories (written by siena/dataflow_stream.py):
//                WEIGHTS_FILE  E words of NM * NP * WB bits; word g * NC + k
//                              holds, at (m * NP + p) * WB, the weight of
//                              term k * NP + p of job g * NM + m
//                BIAS_FILE     NG words of NM * AB bits; word g holds the
//                              biases of jobs g * NM + m, lane 0 in the
//                              low bits
//              OFFS: for cycle e and lane m, the offset in xp of the NP
//              inputs, at (e * NM + m) * OB.
//              With E = 1 every lane always uses the same weights: they come
//              in WEIGHTS, as constants, and not from a memory, so synthesis
//              can make each product a multiplication by a constant. The
//              same for the biases in BIASES when NG = 1.
// ======================================================================== //
module stream_layer #(
    parameter NI           = 32,        // inputs
    parameter NK           = 32,        // terms per job
    parameter NJ           = 5,         // jobs, the outputs
    parameter NM           = 1,         // lanes
    parameter NP           = 1,         // products per cycle in each lane
    parameter PADL         = 0,         // zeros before the inputs
    parameter NX           = 32,        // padded input length
    parameter OB           = 6,         // bits of an offset
    parameter OFFS         = 0,         // offsets, see above
    parameter XB           = 16,        // input bits
    parameter WB           = 16,        // weight bits
    parameter AB           = 40,        // accumulator bits
    parameter YB           = 16,        // output bits
    parameter SHIFT        = 10,        // bits dropped from the accumulator
    parameter RELU         = 0,
    parameter LEAK         = 0,         // leaky ReLU: negatives >>> LEAK (0: none)
    parameter CLIP         = 0,         // 1: y limited to [LO, HI] (relu6, hard tanh...)
    parameter LO           = 0,
    parameter HI           = 0,
    parameter CURVE        = 0,         // 1: a curve, sigmoid or tanh (see requant)
    parameter CIXB         = 1,
    parameter CD           = 0,
    parameter CTW          = 1,
    parameter CTOP         = 0,
    parameter CMIR         = 0,
    parameter CTAB         = 0,
    parameter WEIGHTS_FILE = "",
    parameter BIAS_FILE    = "",
    parameter WEIGHTS      = 0,         // the one weight word, when E = 1
    parameter BIASES       = 0          // the one bias word, when NG = 1
)(
    input              clk,
    input              rst,
    input  [NI*XB-1:0] x,               // x[i] in x[i*XB +: XB]
    input              in_valid,
    output [NJ*YB-1:0] y,               // y[q] in y[q*YB +: YB]
    output             out_valid
);

    localparam NG = (NJ + NM - 1) / NM;         // groups
    localparam NC = (NK + NP - 1) / NP;         // cycles per group
    localparam E  = NC * NG;                    // cycles per sample
    localparam L  = (NP > 1) ? $clog2(NP) : 0;  // levels of the adder tree
    localparam KB = (NC > 1) ? $clog2(NC) : 1;
    localparam GB = (NG > 1) ? $clog2(NG) : 1;
    localparam EB = (E > 1) ? $clog2(E) : 1;
    localparam [7:0] SHIFT_B = SHIFT;

// Auxiliar Wires
    wire                busy;
    wire       [KB-1:0] k;
    wire       [GB-1:0] g;
    wire       [EB-1:0] e;
    wire                first;
    wire                last;
    wire [NM*NP*XB-1:0] x_lanes;
    wire [NM*NP*WB-1:0] w;
    wire                v_s;
    wire                first_s;
    wire                last_s;
    wire       [GB-1:0] g_s;
    wire    [NM*AB-1:0] bias;
    wire    [NM*AB-1:0] acc;
    wire                done;
    wire       [GB-1:0] g_d;
    wire    [NM*YB-1:0] sat;

// Instances
    stream_seq #(
        .NC(NC),
        .NG(NG),
        .KB(KB),
        .GB(GB),
        .EB(EB)
    ) u_seq (
        .clk(clk),
        .rst(rst),
        .start(in_valid),
        .busy(busy),
        .k(k),
        .g(g),
        .e(e),
        .first(first),
        .last(last)
    );

    stream_sel #(
        .NI(NI),
        .PADL(PADL),
        .NX(NX),
        .NP(NP),
        .NM(NM),
        .E(E),
        .EB(EB),
        .OB(OB),
        .XB(XB),
        .OFFS(OFFS)
    ) u_sel (
        .clk(clk),
        .load(in_valid),
        .x(x),
        .e(e),
        .x_lanes(x_lanes)
    );

    generate if (E == 1) begin : g_wconst
        assign w = WEIGHTS;
    end else begin : g_wmem
        rom #(
            .WIDTH(NM * NP * WB),
            .DEPTH(E),
            .INIT_FILE(WEIGHTS_FILE)
        ) u_weights (
            .clk(clk),
            .addr(e),
            .data(w)
        );
    end endgenerate

    // the control of cycle e, from S0 to the accumulator (S2+L)
    delay #(
        .W(3 + GB),
        .D(2 + L)
    ) u_tags (
        .clk(clk),
        .rst(rst),
        .d({busy, first, last, g}),
        .q({v_s, first_s, last_s, g_s})
    );

    generate if (NG == 1) begin : g_bconst
        assign bias = BIASES;
    end else begin : g_bmem
        rom #(
            .WIDTH(NM * AB),
            .DEPTH(NG),
            .INIT_FILE(BIAS_FILE)
        ) u_bias (
            .clk(clk),
            .addr(g_s),
            .data(bias)
        );
    end endgenerate

    genvar m;
    generate for (m = 0; m < NM; m = m + 1) begin : g_lane
        mac_tree #(
            .NP(NP),
            .XB(XB),
            .WB(WB),
            .AB(AB)
        ) u_mac (
            .clk(clk),
            .x(x_lanes[m*NP*XB +: NP*XB]),
            .w(w[m*NP*WB +: NP*WB]),
            .en(v_s),
            .first(first_s),
            .acc(acc[m*AB +: AB])
        );
    end endgenerate

    // a group is done the cycle after its last term is accumulated
    delay #(
        .W(1 + GB),
        .D(1)
    ) u_done (
        .clk(clk),
        .rst(rst),
        .d({v_s & last_s, g_s}),
        .q({done, g_d})
    );

    requant_bank #(
        .NM(NM),
        .AB(AB),
        .YB(YB),
        .SB(8),
        .LEAK(LEAK),
        .CLIP(CLIP),
        .LO(LO),
        .HI(HI),
        .CURVE(CURVE),
        .CIXB(CIXB),
        .CD(CD),
        .CTW(CTW),
        .CTOP(CTOP),
        .CMIR(CMIR),
        .CTAB(CTAB)
    ) u_requant (
        .acc(acc),
        .bias(bias),
        .shift(SHIFT_B),
        .relu_en(RELU != 0),
        .y(sat)
    );

    stream_out #(
        .NJ(NJ),
        .NM(NM),
        .YB(YB),
        .GB(GB)
    ) u_out (
        .clk(clk),
        .rst(rst),
        .done(done),
        .g(g_d),
        .sat(sat),
        .y(y),
        .out_valid(out_valid)
    );

endmodule
