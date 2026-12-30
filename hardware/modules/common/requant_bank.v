`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: requant_bank
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: NM requant lanes side by side, one per MAC, sharing the
//              shift and relu_en of the layer (the shift is SHIFT_MIN plus
//              shift), and LEAK, CLIP, LO, HI and the curve (see requant).
//              Lane m reads acc and bias at [m*AB +: AB] and writes y at
//              [m*YB +: YB]. Combinational.
// ======================================================================== //
module requant_bank #(
    parameter NM = 1,                   // lanes
    parameter AB = 40,                  // accumulator bits
    parameter YB = 16,                  // output bits
    parameter SB = 8,                   // shift bits
    parameter SHIFT_MIN = 0,            // shift common to every layer
    parameter LEAK = 0,                 // leaky ReLU: negatives >>> LEAK (0: none)
    parameter CLIP = 0,                 // 1: y limited to [LO, HI]
    parameter LO = 0,
    parameter HI = 0,
    parameter CURVE = 0,                // 1: a curve, sigmoid or tanh (see requant)
    parameter CIXB = 1,
    parameter CD = 0,
    parameter CTW = 1,
    parameter CTOP = 0,
    parameter CMIR = 0,
    parameter CTAB = 0
)(
    input  [NM*AB-1:0] acc,
    input  [NM*AB-1:0] bias,
    input     [SB-1:0] shift,
    input              relu_en,
    output [NM*YB-1:0] y
);

// Instances
    genvar m;
    generate for (m = 0; m < NM; m = m + 1) begin : g_lane
        requant #(
            .AB(AB),
            .YB(YB),
            .SB(SB),
            .SHIFT_MIN(SHIFT_MIN),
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
            .acc(acc[m*AB +: AB]),
            .bias(bias[m*AB +: AB]),
            .shift(shift),
            .relu_en(relu_en),
            .y(y[m*YB +: YB])
        );
    end endgenerate

endmodule
