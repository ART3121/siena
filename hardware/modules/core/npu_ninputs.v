`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_ninputs
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The network's number of inputs minus 1, written through the
//              load port (cfg_sel = 3). Only a conv1D network needs it: its
//              inputs are not those of the first layer's sum.
// ======================================================================== //
module npu_ninputs #(
    parameter KB = 6                    // bits of an activation index
)(
    input               clk,
    input               we,
    input      [KB-1:0] data,
    output reg [KB-1:0] inputs_m1
);

    always @(posedge clk) if (we) inputs_m1 <= data;

endmodule
