`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: dense
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Dense layer with NM MACs of NP products per cycle:
//                y[j] = sat(relu((bias[j] + sum of w[j][k] * x[k]) >>> SHIFT))
//              with LEAK and CLIP, if given, around relu and sat, or a
//              curve (sigmoid, tanh) in their place (see requant). The
//              arithmetic is that of siena/reference.py, and the result
//              must match it bit for bit for any NM.
//
//              NM and NP are the multiplier knob: the layer has NM * NP.
//              The NM MACs work in parallel, each on the sum of one output:
//              in group g, MAC m computes output g * NM + m. Each MAC adds
//              NP products per cycle over the same NP inputs. There are
//              NG = ceil(NO / NM) groups of NC = ceil(NI / NP) cycles. Where
//              NM does not divide NO or NP does not divide NI, the leftover
//              weights are zero.
//
//              Interface, on both sides: data, valid and ready. The input is
//              accepted when in_valid and in_ready are both 1 and is stored
//              inside (x_rot_reg); x may change afterwards. The output is
//              valid while out_valid is 1 and is delivered in the cycle where
//              out_ready is also 1. The layer takes another input only after
//              delivering its output.
//
//              Timing: NC * NG + 3 cycles from the accepted input to
//              out_valid.
//                cycle t      dense_seq sets address g * NC + k on the
//                             weight memory
//                cycle t + 1  the weights and the NP inputs reach the MACs
//                cycle t + 2  after a group's last term, requant_bank turns
//                             the sums into outputs and dense_out stores them
//
//              Memories (written by siena/dataflow_handshake.py):
//                WEIGHTS_FILE  NG * NC words of NM * NP * WB bits; word
//                              g * NC + k holds w[g * NM + m][k * NP + p] at
//                              (m * NP + p) * WB
//                BIAS_FILE     NG words of NM * AB bits; word g holds the
//                              biases of outputs g * NM + m, MAC 0 in the low
//                              bits, zeros where there is no output
// ======================================================================== //
module dense #(
    parameter NI           = 32,        // inputs
    parameter NO           = 5,         // outputs
    parameter NM           = 1,         // MACs in parallel, 1 to NO
    parameter NP           = 1,         // products per cycle in each MAC, 1 to NI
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
    parameter BIAS_FILE    = ""
)(
    input              clk,
    input              rst,
    input  [NI*XB-1:0] x,               // x[k] in x[k*XB +: XB]
    input              in_valid,
    output             in_ready,
    output [NO*YB-1:0] y,               // y[j] in y[j*YB +: YB]
    output             out_valid,
    input              out_ready
);

    localparam NG = (NO + NM - 1) / NM;         // output groups
    localparam NC = (NI + NP - 1) / NP;         // cycles per group
    localparam KB = (NC > 1) ? $clog2(NC) : 1;
    localparam GB = (NG > 1) ? $clog2(NG) : 1;
    localparam EB = (NC * NG > 1) ? $clog2(NC * NG) : 1;
    localparam [7:0] SHIFT_B = SHIFT;

// Auxiliar Wires
    wire                accept;
    wire                busy;
    wire       [KB-1:0] k;
    wire       [GB-1:0] g;
    wire       [EB-1:0] addr;
    wire                last_k;
    wire                drain;
    wire    [NP*XB-1:0] x_cur;
    wire                v1;
    wire                first1;
    wire       [GB-1:0] g1;
    wire    [NP*XB-1:0] x1;
    wire                done2;
    wire       [GB-1:0] g2;
    wire [NM*NP*WB-1:0] w;
    wire    [NM*AB-1:0] bias;
    wire    [NM*AB-1:0] acc;
    wire    [NM*YB-1:0] sat;

// Instances
    dense_seq #(
        .NC(NC),
        .NG(NG),
        .KB(KB),
        .GB(GB),
        .EB(EB)
    ) u_seq (
        .clk(clk),
        .rst(rst),
        .in_valid(in_valid),
        .drain(drain),
        .out_valid(out_valid),
        .in_ready(in_ready),
        .accept(accept),
        .busy(busy),
        .k(k),
        .g(g),
        .addr(addr),
        .last_k(last_k)
    );

    x_rot_reg #(
        .NI(NI),
        .NP(NP),
        .XB(XB)
    ) u_x (
        .clk(clk),
        .rst(rst),
        .load(accept),
        .rot(busy),
        .x(x),
        .x_cur(x_cur)
    );

    rom #(
        .WIDTH(NM * NP * WB),
        .DEPTH(NC * NG),
        .INIT_FILE(WEIGHTS_FILE)
    ) u_weights (
        .clk(clk),
        .addr(addr),
        .data(w)
    );

    dense_pipe #(
        .NP(NP),
        .XB(XB),
        .GB(GB),
        .KB(KB)
    ) u_pipe (
        .clk(clk),
        .rst(rst),
        .busy(busy),
        .k(k),
        .last_k(last_k),
        .g(g),
        .x_cur(x_cur),
        .v1(v1),
        .first1(first1),
        .g1(g1),
        .x1(x1),
        .done2(done2),
        .g2(g2),
        .drain(drain)
    );

    rom #(
        .WIDTH(NM * AB),
        .DEPTH(NG),
        .INIT_FILE(BIAS_FILE)
    ) u_bias (
        .clk(clk),
        .addr(g1),
        .data(bias)
    );

    genvar m;
    generate for (m = 0; m < NM; m = m + 1) begin : g_mac
        mac_par #(
            .NP(NP),
            .XB(XB),
            .WB(WB),
            .AB(AB)
        ) u_mac (
            .clk(clk),
            .clr(v1 & first1),
            .en(v1),
            .x(x1),
            .w(w[m*NP*WB +: NP*WB]),
            .acc(acc[m*AB +: AB])
        );
    end endgenerate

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

    dense_out #(
        .NO(NO),
        .NM(NM),
        .YB(YB),
        .GB(GB)
    ) u_out (
        .clk(clk),
        .rst(rst),
        .done2(done2),
        .g2(g2),
        .sat(sat),
        .out_ready(out_ready),
        .y(y),
        .out_valid(out_valid)
    );

endmodule
