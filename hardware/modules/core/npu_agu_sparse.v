`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_agu_sparse
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Address generator of the NPU in sparse form. The weight
//              words go by in a row while run, one per cycle, until stop
//              (the mark in the last word of the layer); each word carries
//              its own activation index, so there are no counters here.
//              clr_ptr comes from npu_fsm. Synchronous reset.
// ======================================================================== //
module npu_agu_sparse #(
    parameter PB = 13                   // bits of a weight address
)(
    input               clk,
    input               rst,
    input               run,
    input               stop,
    input               clr_ptr,
    output reg [PB-1:0] pp
);

    always @(posedge clk) begin
        if      (rst | clr_ptr) pp <= {PB{1'b0}};
        else if (run & ~stop)   pp <= pp + 1'b1;
    end

endmodule
