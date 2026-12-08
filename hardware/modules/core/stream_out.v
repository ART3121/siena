`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: stream_out
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The output register of a stream layer. When group g is done,
//              its NM results go to outputs g * NM + m (the ones past NJ
//              are dropped). After the last group, out_valid is 1 for one
//              cycle: there is no ready, the next layer takes the outputs in
//              that cycle. y keeps them until the next sample's groups write
//              over them.
// ======================================================================== //
module stream_out #(
    parameter NJ = 5,                   // outputs
    parameter NM = 1,                   // lanes per group
    parameter YB = 16,                  // output bits
    parameter GB = 1                    // group bits
)(
    input                    clk,
    input                    rst,
    input                    done,
    input           [GB-1:0] g,
    input        [NM*YB-1:0] sat,
    output reg   [NJ*YB-1:0] y,
    output reg               out_valid
);

    localparam NG = (NJ + NM - 1) / NM;

    genvar j;
    generate for (j = 0; j < NJ; j = j + 1) begin : g_out
        always @(posedge clk)
            if (done && g == j / NM) y[j*YB +: YB] <= sat[(j % NM)*YB +: YB];
    end endgenerate

    always @(posedge clk)
        out_valid <= rst ? 1'b0 : done && ({1'b0, g} == NG - 1);

endmodule
