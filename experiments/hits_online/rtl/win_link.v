`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: win_link
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Offers the NI words of the oldest queued window to a SAPHO
//              processor, one at a time, over one of its links: the program
//              takes each with cade_sync(k), which waits while no word is
//              offered. The protocol is that of link_tx (YANC 9.1 link):
//              taqui flips when a word is offered, and the word is taken
//              when the processor's cade matches taqui again. cade_dado is
//              the word, sign-extended to NB bits, and holds still while it
//              is offered. After the last word, pop removes the window from
//              the queue. Same clock as the processor. Synchronous reset.
// ======================================================================== //
module win_link #(
    parameter NB = 18,                  // processor word
    parameter XB = 18,                  // bits of one window word
    parameter NI = 7                    // words per window
)(
    input                  clk,
    input                  rst,
    input                  cade,
    input                  empty,
    input      [NI*XB-1:0] head,
    output reg             taqui,
    output        [NB-1:0] cade_dado,
    output                 pop
);

    localparam IW = $clog2(NI);

// Auxiliar Registers
    reg [IW-1:0] idx;                   // the word whose turn it is
    reg          offered;               // it is on cade_dado, waiting for the processor

// Auxiliar Wires
    wire [XB-1:0] word  = head[idx*XB +: XB];
    wire          taken = offered & (taqui == cade);

    assign cade_dado = {{(NB-XB+1){word[XB-1]}}, word[XB-2:0]};
    assign pop       = taken & (idx == NI - 1);

    always @(posedge clk) begin
        if (rst) begin
            taqui   <= 1'b0;
            idx     <= {IW{1'b0}};
            offered <= 1'b0;
        end else if (!offered) begin
            if (!empty) begin
                taqui   <= ~taqui;
                offered <= 1'b1;
            end
        end else if (taken) begin
            offered <= 1'b0;
            idx     <= (idx == NI - 1) ? {IW{1'b0}} : idx + 1'b1;
        end
    end

endmodule
