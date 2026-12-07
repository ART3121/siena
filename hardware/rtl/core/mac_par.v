`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: mac_par
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Multiply-accumulate of NP products per cycle: adds NP terms
//              w * x at once and accumulates them. With NP = 1 it is
//              rtl/core/mac.v, and the control signals are the same:
//                clr and en   start a new sum with this cycle's terms
//                clr alone    clear the accumulator
//                en alone     acc <= acc + sum of the NP products
//              x[p] is in x[p*XB +: XB] and w[p] in w[p*WB +: WB]. AB must
//              hold the whole sum. The NP products and their sum are done
//              in the same cycle, so the combinational path grows with NP.
// ======================================================================== //
module mac_par #(
    parameter NP = 1,
    parameter XB = 16,
    parameter WB = 16,
    parameter AB = 40
)(
    input                    clk,
    input                    clr,
    input                    en,
    input         [NP*XB-1:0] x,
    input         [NP*WB-1:0] w,
    output reg signed [AB-1:0] acc
);

// Auxiliar Registers
    reg signed    [AB-1:0] sum;
    reg signed    [XB-1:0] xp;
    reg signed    [WB-1:0] wp;
    reg signed [XB+WB-1:0] prod;
    integer p;

// Sum of the NP products
    always @(*) begin
        sum = {AB{1'b0}};
        for (p = 0; p < NP; p = p + 1) begin
            xp   = x[p*XB +: XB];
            wp   = w[p*WB +: WB];
            prod = wp * xp;
            sum  = sum + {{(AB-XB-WB){prod[XB+WB-1]}}, prod};
        end
    end

// Accumulator
    always @(posedge clk) begin
        if      (clr & en) acc <= sum;
        else if (clr)      acc <= {AB{1'b0}};
        else if (en)       acc <= acc + sum;
    end

endmodule
