`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: requant
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Post-processing of one accumulator, the arithmetic of
//              siena/reference.py:
//                y = sat(relu((acc + bias) >>> shift))
//              relu_en = 1 turns negative values into zero; sat clamps to
//              the YB-bit signed range. A constant shift or relu_en (a layer
//              with a fixed shift, a network with no ReLU) is folded by
//              synthesis. Combinational.
// ======================================================================== //
module requant #(
    parameter AB = 40,                  // accumulator bits
    parameter YB = 16,                  // output bits
    parameter SB = 8                    // shift bits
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
    wire signed [AB-1:0] shifted = biased >>> shift;
    wire signed [AB-1:0] activ   = (relu_en && shifted < 0) ? {AB{1'b0}} : shifted;

// Saturation
    assign y = (activ > Y_MAX) ? Y_MAX[YB-1:0] :
               (activ < Y_MIN) ? Y_MIN[YB-1:0] : activ[YB-1:0];

endmodule
