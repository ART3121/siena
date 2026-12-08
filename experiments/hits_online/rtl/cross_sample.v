`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: cross_sample
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Carries one word per cycle of a slow clock (the bunch
//              crossing, clk_src) into a clock K times faster (clk_dst), for
//              a circuit that takes one input every K cycles and has no
//              ready. On the slow side the word is registered and tick flips
//              with it, every cycle. On the fast side tick goes through two
//              flip-flops; a change of it means a new word, which has been
//              still since tick flipped and stays still for K fast cycles,
//              so it is taken as it is: x_dst holds it and valid_dst is 1
//              for one cycle.
//
//              The two clocks must come from one PLL, the fast one exactly K
//              times the slow one, with K of 3 or more: then tick is seen
//              the same number of cycles after every flip, and valid_dst
//              comes exactly every K fast cycles. With unrelated clocks the
//              interval would be K - 1 or K + 1 now and then, and a circuit
//              made for K cycles per input could not take K - 1.
//
//              Timing constraints the crossing needs (not written here): a
//              false path (or set_max_delay) into the first flip-flop of
//              tick, and a set_max_delay of about one fast period on word.
//              Synchronous reset on each side.
// ======================================================================== //
module cross_sample #(
    parameter XB = 18                   // bits of the word
)(
    input               clk_src,
    input               rst_src,
    input      [XB-1:0] x_src,
    input               clk_dst,
    input               rst_dst,
    output reg [XB-1:0] x_dst,
    output reg          valid_dst
);

// Auxiliar Registers
    reg [XB-1:0] word;                  // slow side: the word of this crossing
    reg          tick;                  // slow side: flips with every word
    reg    [2:0] sync;                  // fast side: tick through two flip-flops, and one more to compare

// Slow side
    always @(posedge clk_src) begin
        if (rst_src) begin
            word <= {XB{1'b0}};
            tick <= 1'b0;
        end else begin
            word <= x_src;
            tick <= ~tick;
        end
    end

// Fast side
    always @(posedge clk_dst) begin
        if (rst_dst) begin
            sync      <= 3'b000;
            x_dst     <= {XB{1'b0}};
            valid_dst <= 1'b0;
        end else begin
            sync      <= {sync[1:0], tick};
            valid_dst <= sync[2] ^ sync[1];
            if (sync[2] ^ sync[1]) x_dst <= word;
        end
    end

endmodule
