`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: mac
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Fixed-point multiply-accumulate, one term per cycle.
//                clr and en   start a new sum with this cycle's term
//                clr alone    clear the accumulator
//                en alone     acc <= acc + w * x
//                neither      hold
//              A sum can follow the previous one with no idle cycle: its
//              first term enters with clr. AB must hold the whole sum
//              (XB + WB + log2 of the number of terms, plus one bit if the
//              bias is added later): the accumulator wraps, it does not
//              saturate.
// ======================================================================== //
module mac #(
    parameter XB = 16,
    parameter WB = 16,
    parameter AB = 40
)(
    input                    clk,
    input                    clr,
    input                    en,
    input      signed [XB-1:0] x,
    input      signed [WB-1:0] w,
    output reg signed [AB-1:0] acc
);

// Auxiliar Wires
    wire signed [XB+WB-1:0] prod     = w * x;
    wire signed    [AB-1:0] prod_ext = {{(AB-XB-WB){prod[XB+WB-1]}}, prod};

// Accumulator
    always @(posedge clk) begin
        if      (clr & en) acc <= prod_ext;
        else if (clr)      acc <= {AB{1'b0}};
        else if (en)       acc <= acc + prod_ext;
    end

endmodule
