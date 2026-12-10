`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: dense_out
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Output bank of the dense layer. When group g2 is done
//              (done2), its NM results (sat, lane m at [m*YB +: YB]) are
//              stored in y: output j belongs to group j / NM and lane j % NM,
//              fixed at elaboration, so there is no index arithmetic in the
//              circuit. out_valid rises after the last group and falls in the
//              cycle the output is taken (out_ready). Synchronous reset.
// ======================================================================== //
module dense_out #(
    parameter NO = 5,                   // outputs
    parameter NM = 1,                   // lanes per group
    parameter YB = 16,                  // output bits
    parameter GB = 1                    // group bits
)(
    input                    clk,
    input                    rst,
    input                    done2,
    input           [GB-1:0] g2,
    input        [NM*YB-1:0] sat,
    input                    out_ready,
    output reg   [NO*YB-1:0] y,
    output reg               out_valid
);

    localparam NG = (NO + NM - 1) / NM;

// Output registers
    genvar j;
    generate for (j = 0; j < NO; j = j + 1) begin : g_out
        always @(posedge clk)
            if (done2 && g2 == j / NM) y[j*YB +: YB] <= sat[(j % NM)*YB +: YB];
    end endgenerate

// Valid flag
    always @(posedge clk) begin
        if      (rst)                   out_valid <= 1'b0;
        else if (done2 && g2 == NG - 1) out_valid <= 1'b1;
        else if (out_ready)             out_valid <= 1'b0;
    end

endmodule
