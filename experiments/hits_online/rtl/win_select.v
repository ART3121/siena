`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: win_select
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Turns the ADC samples of one readout channel, one per bunch
//              crossing, into the input windows of a network that estimates
//              the amplitude of a pulse from NI samples. Each sample loses
//              the pedestal, is saturated to SB signed bits and is scaled by
//              2^FA, the network's input scale; the last NI of them are
//              kept, the oldest in the low bits of window. trig marks a
//              window whose central sample is a local maximum (larger than
//              the one before it, not smaller than the one after it) at
//              THRESH counts or more above the pedestal. It is the trigger
//              of the online reconstruction: only those windows go to the
//              network. Synchronous reset.
// ======================================================================== //
module win_select #(
    parameter SB       = 12,            // ADC sample bits (unsigned at the input)
    parameter XB       = 18,            // network activation bits: SB + FA
    parameter FA       = 6,             // fraction bits of the network input
    parameter NI       = 7,             // samples per window (odd)
    parameter PEDESTAL = 30,            // ADC counts
    parameter THRESH   = 20             // ADC counts above the pedestal
)(
    input                  clk,
    input                  rst,
    input         [SB-1:0] sample,
    output                 trig,
    output     [NI*XB-1:0] window
);

    localparam MID = NI / 2;
    localparam signed [SB:0] HI = (1 <<< (SB - 1)) - 1;
    localparam signed [SB:0] LO = -(1 <<< (SB - 1));

// Auxiliar Wires
    wire signed   [SB:0] diff = $signed({1'b0, sample}) - PEDESTAL;
    wire signed [SB-1:0] sat  = (diff > HI) ? HI[SB-1:0] : (diff < LO) ? LO[SB-1:0] : diff[SB-1:0];

// Auxiliar Registers
    reg signed [SB-1:0] s [0:NI-1];     // s[NI-1] is the newest sample
    integer k;

    always @(posedge clk) begin
        if (rst) begin
            for (k = 0; k < NI; k = k + 1) s[k] <= {SB{1'b0}};
        end else begin
            for (k = 0; k < NI - 1; k = k + 1) s[k] <= s[k + 1];
            s[NI-1] <= sat;
        end
    end

    assign trig = (s[MID] > s[MID-1]) & (s[MID] >= s[MID+1]) & (s[MID] >= THRESH);

    genvar g;
    generate
        for (g = 0; g < NI; g = g + 1) begin : scale
            wire signed [XB-1:0] ext = s[g];        // sign-extended to XB bits
            assign window[g*XB +: XB] = ext <<< FA;
        end
    endgenerate

endmodule
