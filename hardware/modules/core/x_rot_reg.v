`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: x_rot_reg
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Input register of the dense layer. On load it stores the NI
//              inputs, zero-padded to NC * NP; on rot it rotates NP inputs
//              per cycle, so the inputs of the cycle are always the NP at
//              the bottom (x_cur) and no multiplexer is needed. After NC
//              rotations it is back at the start, ready for the next group.
// ======================================================================== //
module x_rot_reg #(
    parameter NI = 32,                  // inputs
    parameter NP = 1,                   // inputs used per cycle
    parameter XB = 16                   // input bits
)(
    input                    clk,
    input                    rst,
    input                    load,
    input                    rot,
    input        [NI*XB-1:0] x,
    output       [NP*XB-1:0] x_cur
);

    localparam NC = (NI + NP - 1) / NP;
    localparam W  = NC * NP * XB;

// Register
    reg [W-1:0] x_reg;

// Auxiliar Wires
    wire [2*W-1:0] x_dbl = {x_reg, x_reg};     // rotating by NP*XB is taking W bits of the doubled word

    always @(posedge clk) begin
        if (!rst) begin
            if      (load) x_reg <= {{(W-NI*XB){1'b0}}, x};
            else if (rot)  x_reg <= x_dbl[NP*XB +: W];
        end
    end

    assign x_cur = x_reg[NP*XB-1:0];

endmodule
