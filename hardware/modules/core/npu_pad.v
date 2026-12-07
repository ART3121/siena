`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_pad
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Padding at the ends of a conv1D ("same"). The window moves
//              over the sequence with pad_pre zero activations before it;
//              base counts the padding, so the memory index is
//              window + k = base + k - pad_pre. zero_x says the activation
//              read this cycle fell outside the sequence (before pad_pre or
//              at pad_end and after) and must enter the MAC as zero; it is
//              registered, to arrive with the activation the memory
//              delivers. The product by zero is still done.
// ======================================================================== //
module npu_pad #(
    parameter KB = 6                    // bits of an activation index
)(
    input               clk,
    input        [KB:0] base,
    input      [KB-1:0] k,
    input      [KB-1:0] pad_pre,        // zero activations before the sequence
    input        [KB:0] pad_end,        // the padding plus the sequence's activations
    output     [KB-1:0] window,
    output reg          zero_x
);

    wire [KB:0] idx = base + k;         // this cycle's activation, counting the padding

    assign window = base[KB-1:0] - pad_pre;

    always @(posedge clk) zero_x <= (idx < {1'b0, pad_pre}) | (idx >= pad_end);

endmodule
