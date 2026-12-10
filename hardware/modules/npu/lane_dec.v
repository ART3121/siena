`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: lane_dec
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Splits an index into the lane and the word of a memory with
//              NM lanes per word (NM a power of 2): item n is in word n / NM,
//              lane n % NM. lane is one-hot; with NM = 1 it is always 1.
//              Combinational.
// ======================================================================== //
module lane_dec #(
    parameter NM = 1,                   // lanes per word
    parameter IB = 8                    // index bits
)(
    input  [IB-1:0] idx,
    output [NM-1:0] lane,
    output [IB-1:0] word
);

    localparam MB = (NM > 1) ? $clog2(NM) : 1;

// Auxiliar Wires
    wire [NM:0] one_hot = {{NM{1'b0}}, 1'b1} << idx[MB-1:0];

    assign lane = (NM > 1) ? one_hot[NM-1:0] : {NM{1'b1}};
    assign word = idx >> $clog2(NM);

endmodule
