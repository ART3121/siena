`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: stream_window
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The last W samples of a stream, C values each. On in_valid
//              the sample x enters and the oldest leaves; win holds the
//              oldest sample in the low bits and the newest in the high
//              ones, and out_valid follows in_valid by one cycle. Reset
//              fills the window with zeros. With W = 1 it is a register.
// ======================================================================== //
module stream_window #(
    parameter W  = 1,                   // samples in the window
    parameter C  = 1,                   // values per sample
    parameter XB = 16                   // bits per value
)(
    input                     clk,
    input                     rst,
    input                     in_valid,
    input         [C*XB-1:0]  x,
    output reg  [W*C*XB-1:0]  win,
    output reg                out_valid
);

    always @(posedge clk)
        out_valid <= rst ? 1'b0 : in_valid;

    generate if (W == 1) begin : g_reg
        always @(posedge clk)
            if      (rst)      win <= {(C*XB){1'b0}};
            else if (in_valid) win <= x;
    end else begin : g_shift
        always @(posedge clk)
            if      (rst)      win <= {(W*C*XB){1'b0}};
            else if (in_valid) win <= {x, win[W*C*XB-1:C*XB]};
    end endgenerate

endmodule
