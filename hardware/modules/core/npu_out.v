`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_out
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Output register of the NPU. Every group of NM results is
//              registered on y_data; y_valid is 1 for one cycle when the
//              group belongs to the last layer. Synchronous reset of
//              y_valid.
// ======================================================================== //
module npu_out #(
    parameter NM = 1,                   // results per group
    parameter XB = 14                   // activation bits
)(
    input                  clk,
    input                  rst,
    input                  sum_done,
    input                  last_layer,
    input      [NM*XB-1:0] sat,
    output reg             y_valid,
    output reg [NM*XB-1:0] y_data
);

    always @(posedge clk) begin
        y_valid <= rst ? 1'b0 : sum_done & last_layer;
        y_data  <= sat;
    end

endmodule
