`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_window
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The moving window of a conv1D layer. pos counts the
//              positions and base is where the window starts, stride further
//              at each position (pos_end). At start it also keeps the layer's
//              first weight and bias words (pp_first, vp_first), to which the
//              address generator returns at each new position. Without
//              padding, base is the window start in the activation memory.
// ======================================================================== //
module npu_window #(
    parameter KB = 6,                   // bits of an activation index
    parameter BB = 6,                   // bits of base: KB + 1 with padding
    parameter PB = 13,                  // bits of a weight address
    parameter VB = 8                    // bits of a bias address
)(
    input               clk,
    input               start,
    input               pos_end,
    input      [KB-1:0] np_m1,          // positions minus 1
    input      [KB-1:0] stride,
    input      [PB-1:0] pp,
    input      [VB-1:0] vp,
    output              last_pos,
    output reg [BB-1:0] base,
    output reg [PB-1:0] pp_first,
    output reg [VB-1:0] vp_first
);

    reg [KB-1:0] pos;

    assign last_pos = (pos == np_m1);

    always @(posedge clk) begin
        if (start) begin
            pos      <= {KB{1'b0}};
            base     <= {BB{1'b0}};
            pp_first <= pp;
            vp_first <= vp;
        end else if (pos_end) begin
            pos  <= pos + 1'b1;
            base <= base + stride;
        end
    end

endmodule
