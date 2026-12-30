`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: curve
// Author:      Arthur Araújo Martins
// Date:        2026-12-30
//
// Description: An activation that is a curve (sigmoid, tanh), as a table;
//              the arithmetic of siena/reference.py (na_curva):
//                |v| without its D low bits reads the table, and past the
//                table (|v| >= 2^(IXB+D)) the value is TOP; for a negative
//                v the output is MIRROR minus the value
//              and then the output saturates at YB bits. The curve is
//              symmetric about a point, f(-x) = M - f(x), so the table
//              holds x >= 0 only: 2^IXB unsigned entries of TW bits, entry
//              i at [i*TW +: TW], written by siena/curves.py.
//              v first saturates at W = IXB + D + 2 bits, which keeps past
//              the table every |v| that was past it: the absolute value
//              and the comparison are only that wide. The entry is a
//              part-select of TABLE, which synthesis turns into logic: as
//              an array of wires the same table took 176 LUTs and not 95
//              (sigmoid, FA = 8, Yosys for Cyclone V). Combinational.
// ======================================================================== //
module curve #(
    parameter IB     = 16,              // input bits
    parameter YB     = 16,              // output bits
    parameter IXB    = 1,               // index bits: the table has 2^IXB entries
    parameter D      = 0,               // low bits of |v| dropped before the table
    parameter TW     = 1,               // bits of an entry
    parameter TOP    = 0,               // the value past the table
    parameter MIRROR = 0,               // for a negative v, MIRROR minus the value
    parameter [(1<<IXB)*TW-1:0] TABLE = 0
)(
    input  [IB-1:0] v,
    output [YB-1:0] y
);
    localparam W = IXB + D + 2;
    localparam [TW-1:0] TOP_W = TOP;
    localparam [TW-1:0] MIRROR_W = MIRROR;

// The input at W bits
    wire signed [IB-1:0] vi = v;
    wire signed  [W-1:0] s;

    generate if (IB > W) begin : g_sat
        localparam signed [IB-1:0] S_MAX =  (1 <<< (W - 1)) - 1;
        localparam signed [IB-1:0] S_MIN = -(1 <<< (W - 1));
        assign s = (vi > S_MAX) ? S_MAX[W-1:0] : (vi < S_MIN) ? S_MIN[W-1:0] : vi[W-1:0];
    end else begin : g_ext
        assign s = vi;
    end endgenerate

// The value, and its mirror for a negative v
    wire           neg  = s[W-1];
    wire   [W-1:0] a    = neg ? -s : s;                 // |v|, up to 2^(W-1)
    wire           past = |a[W-1:IXB+D];
    wire  [TW-1:0] p    = past ? TOP_W : TABLE[a[IXB+D-1:D]*TW +: TW];
    wire signed [TW+1:0] q = neg ? $signed({2'b00, MIRROR_W}) - $signed({2'b00, p}) : $signed({2'b00, p});

// Saturation
    generate if (TW + 2 > YB) begin : g_out_sat
        localparam signed [TW+1:0] Y_MAX =  (1 <<< (YB - 1)) - 1;
        localparam signed [TW+1:0] Y_MIN = -(1 <<< (YB - 1));
        assign y = (q > Y_MAX) ? Y_MAX[YB-1:0] : (q < Y_MIN) ? Y_MIN[YB-1:0] : q[YB-1:0];
    end else begin : g_out_ext
        wire signed [YB-1:0] q_ext = q;
        assign y = q_ext;
    end endgenerate

endmodule
