`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: stream_sel
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The inputs of each lane of a stream layer, cycle by cycle.
//              On load it stores the layer's NI inputs. The padded input is
//              PADL zeros, the NI inputs, and zeros up to NX. In cycle e,
//              lane m reads the NP inputs that start at offset
//              OFFS[(e*NM + m)*OB +: OB] of the padded input; the generator
//              fills OFFS with the window position and the cycle of the job
//              that lane m does in cycle e. The output is registered: the
//              inputs of cycle e come out one cycle later, with the weights.
//              A load in the cycle of the last e of a sample is safe: that
//              e still reads the stored inputs of before the load.
// ======================================================================== //
module stream_sel #(
    parameter NI   = 32,                // inputs stored
    parameter PADL = 0,                 // zeros before them
    parameter NX   = 32,                // padded length, at least every offset + NP
    parameter NP   = 1,                 // inputs per lane per cycle
    parameter NM   = 1,                 // lanes
    parameter E    = 1,                 // cycles per sample
    parameter EB   = 1,                 // bits of e
    parameter OB   = 1,                 // bits of an offset
    parameter XB   = 16,                // input bits
    parameter [E*NM*OB-1:0] OFFS = 0    // offset of lane m in cycle e
)(
    input                     clk,
    input                     load,
    input         [NI*XB-1:0] x,
    input            [EB-1:0] e,
    output reg [NM*NP*XB-1:0] x_lanes
);

    reg  [NI*XB-1:0] x_reg;
    wire [NX*XB-1:0] x_pad;

    genvar n;
    generate for (n = 0; n < NX; n = n + 1) begin : g_pad
        if (n >= PADL && n < PADL + NI) begin : g_in
            assign x_pad[n*XB +: XB] = x_reg[(n-PADL)*XB +: XB];
        end else begin : g_zero
            assign x_pad[n*XB +: XB] = {XB{1'b0}};
        end
    end endgenerate

    always @(posedge clk)
        if (load) x_reg <= x;

    integer m, i;
    always @(posedge clk) begin
        for (m = 0; m < NM; m = m + 1)
            for (i = 0; i < E; i = i + 1)
                if (e == i)
                    x_lanes[m*NP*XB +: NP*XB] <= x_pad[OFFS[(i*NM+m)*OB +: OB]*XB +: NP*XB];
    end

endmodule
