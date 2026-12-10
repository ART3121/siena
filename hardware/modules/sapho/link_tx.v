`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: link_tx
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Network to processor side of the SAPHO link. It offers the
//              NO outputs one at a time, in order, sign-extended to NB bits
//              on cade_dado: an output is offered (taqui flips) once its
//              group is stored, and taken when the processor's cade matches
//              taqui again. idx is the output whose turn it is, rd_grp its
//              group and pos its place in the group. After the last output,
//              clear empties the buffer and the network takes inputs again.
//              The offer and grp change on the same edge: in the first cycle
//              the processor can see taqui flipped, grp already holds the
//              current group. Synchronous reset.
// ======================================================================== //
module link_tx #(
    parameter NB = 32,                  // processor word
    parameter XB = 14,                  // network activation bits
    parameter NM = 1,                   // outputs per group
    parameter NO = 5,                   // network outputs
    parameter LG = 1,                   // outputs kept from each group: min(NO, NM)
    parameter SW = 3,                   // bits of an output index
    parameter GW = 3                    // bits of the number of stored groups
)(
    input                    clk,
    input                    rst,
    input                    cade,
    input           [GW-1:0] stored,
    input        [LG*XB-1:0] grp,
    output reg               taqui,
    output          [NB-1:0] cade_dado,
    output          [SW-1:0] rd_grp,
    output                   clear
);

    localparam MB = $clog2(NM);                 // bits of the position within a group

// Auxiliar Registers
    reg [SW-1:0] idx;                           // the output whose turn it is
    reg          offered;                       // it is on cade_dado, waiting for the processor

// Auxiliar Wires
    wire [SW-1:0] pos   = idx & ((1 << MB) - 1);
    wire [XB-1:0] word  = grp[pos*XB +: XB];
    wire          taken = offered & (taqui == cade);

    assign rd_grp    = idx >> MB;
    assign cade_dado = {{(NB-XB){word[XB-1]}}, word};
    assign clear     = taken & (idx == NO - 1);

    always @(posedge clk) begin
        if (rst) begin
            taqui   <= 1'b0;
            idx     <= {SW{1'b0}};
            offered <= 1'b0;
        end else if (!offered) begin
            if (rd_grp < stored) begin          // the current output's group is already stored
                taqui   <= ~taqui;
                offered <= 1'b1;
            end
        end else if (taken) begin
            offered <= 1'b0;
            idx     <= (idx == NO - 1) ? {SW{1'b0}} : idx + 1'b1;
        end
    end

endmodule
