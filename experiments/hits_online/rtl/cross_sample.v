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
//              Timing constraints: none of its own. The two clocks are
//              declared as they are, related (two outputs of one PLL), and
//              the crossing stays an ordinary synchronous path, with no
//              false path and no set_max_delay: the setup check of one fast
//              period and the hold check, on tick and on word, are what
//              keeps tick seen the same number of cycles after every flip.
//              With a false path the tool could give tick any delay, and
//              the interval could change with voltage and temperature.
//              Checked in Quartus with K = 5 on a Cyclone V (hits_quartus.py,
//              item frente): the crossing has 1.7 ns of setup slack in the
//              5 ns and 0.2 ns of hold slack, the worst of the four timing
//              models.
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
