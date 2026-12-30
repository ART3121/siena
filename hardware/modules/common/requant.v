`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: requant
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Post-processing of one accumulator, the arithmetic of
//              siena/reference.py:
//                y = sat(relu((acc + bias) >>> (SHIFT_MIN + shift)))
//              relu_en = 1 turns negative values into zero; sat clamps to
//              the YB-bit signed range. SHIFT_MIN is the shift every layer
//              has at least, and costs only wiring; shift is what a layer
//              adds to it, SB bits, so the variable shifter only covers the
//              range the networks use. A constant shift or relu_en (every
//              layer with the same shift, a network with no ReLU) is folded
//              by synthesis.
//              The activations past ReLU, constants of the instance (a
//              dataflow layer; the NPU leaves them at 0 and has npu_act):
//              LEAK = k shifts negative values right by k after the ReLU
//              (a leaky ReLU of slope 2^-k), and CLIP = 1 limits y to
//              [LO, HI], which lie inside the YB-bit range (relu6, hard
//              tanh, hard sigmoid). Saturating and then limiting is one
//              comparison to each of the nearer bounds. CURVE = 1 gives y
//              the curve of curve.v instead (sigmoid, tanh), with the
//              parameters CIXB, CD, CTW, CTOP, CMIR and CTAB, written by
//              siena/curves.py. Combinational.
// ======================================================================== //
module requant #(
    parameter AB = 40,                  // accumulator bits
    parameter YB = 16,                  // output bits
    parameter SB = 8,                   // shift bits
    parameter SHIFT_MIN = 0,            // shift common to every layer
    parameter LEAK = 0,                 // leaky ReLU: negatives >>> LEAK (0: none)
    parameter CLIP = 0,                 // 1: y limited to [LO, HI]
    parameter signed [AB-1:0] LO = 0,
    parameter signed [AB-1:0] HI = 0,
    parameter CURVE = 0,                // 1: y is a curve (curve.v)
    parameter CIXB = 1,                 // its index bits, bits dropped, bits of an entry,
    parameter CD = 0,                   // top and mirror (curve.v)
    parameter CTW = 1,
    parameter CTOP = 0,
    parameter CMIR = 0,
    parameter CTAB = 0                  // its table
)(
    input  signed [AB-1:0] acc,
    input  signed [AB-1:0] bias,
    input         [SB-1:0] shift,
    input                  relu_en,
    output        [YB-1:0] y
);

    localparam signed [AB-1:0] Y_MAX =  (1 <<< (YB - 1)) - 1;
    localparam signed [AB-1:0] Y_MIN = -(1 <<< (YB - 1));

// Auxiliar Wires
    wire signed [AB-1:0] biased  = acc + bias;
    wire signed [AB-1:0] shifted = (biased >>> SHIFT_MIN) >>> shift;
    wire signed [AB-1:0] activ   = (relu_en && shifted < 0) ? {AB{1'b0}} : shifted;

// Saturation; with LEAK or CLIP, the activations past ReLU around it, and
// with CURVE the curve before it. Without them the logic is written as it
// was before them, so that synthesis gives the same result as then
    generate if (CURVE != 0) begin : g_curve
        curve #(
            .IB(AB),
            .YB(YB),
            .IXB(CIXB),
            .D(CD),
            .TW(CTW),
            .TOP(CTOP),
            .MIRROR(CMIR),
            .TABLE(CTAB)
        ) u_curve (
            .v(activ),
            .y(y)
        );
    end else if (LEAK == 0 && CLIP == 0) begin : g_relu
        assign y = (activ > Y_MAX) ? Y_MAX[YB-1:0] :
                   (activ < Y_MIN) ? Y_MIN[YB-1:0] : activ[YB-1:0];
    end else begin : g_past_relu
        localparam signed [AB-1:0] Y_HI = (CLIP != 0 && HI < Y_MAX) ? HI : Y_MAX;
        localparam signed [AB-1:0] Y_LO = (CLIP != 0 && LO > Y_MIN) ? LO : Y_MIN;
        wire signed [AB-1:0] leaked = (activ < 0) ? (activ >>> LEAK) : activ;
        assign y = (leaked > Y_HI) ? Y_HI[YB-1:0] :
                   (leaked < Y_LO) ? Y_LO[YB-1:0] : leaked[YB-1:0];
    end endgenerate

endmodule
