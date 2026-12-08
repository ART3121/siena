`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: sample_scale
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: One ADC sample in the input scale of the network: the
//              pedestal is taken away, the difference is saturated to SB
//              signed bits (the range the network was quantized for) and
//              multiplied by 2^FA, the fraction bits of the network input.
//              Combinational.
// ======================================================================== //
module sample_scale #(
    parameter SB       = 12,            // ADC sample bits (unsigned at the input)
    parameter XB       = 18,            // network input bits: SB + FA
    parameter FA       = 6,             // fraction bits of the network input
    parameter PEDESTAL = 30             // ADC counts
)(
    input  [SB-1:0] sample,
    output [XB-1:0] x
);

    localparam signed [SB:0] HI = (1 <<< (SB - 1)) - 1;
    localparam signed [SB:0] LO = -(1 <<< (SB - 1));

// Auxiliar Wires
    wire signed   [SB:0] diff = $signed({1'b0, sample}) - PEDESTAL;
    wire signed [SB-1:0] sat  = (diff > HI) ? HI[SB-1:0] : (diff < LO) ? LO[SB-1:0] : diff[SB-1:0];
    wire signed [XB-1:0] ext  = sat;    // sign-extended to XB bits

    assign x = ext <<< FA;

endmodule
