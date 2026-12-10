`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_cfg_dec
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Load port decoder of the NPU. cfg_sel picks the memory
//              written by cfg_we: 0 commands, 1 weights, 2 biases, 3 the
//              network's number of inputs minus 1 (conv1D only). With NM
//              lanes the address of a weight or a bias is word * NM + lane:
//              we_w and we_b are one-hot over the lanes and word is the
//              memory address. Combinational.
// ======================================================================== //
module npu_cfg_dec #(
    parameter NM = 1                    // lanes per word
)(
    input           cfg_we,
    input    [ 1:0] cfg_sel,
    input    [23:0] cfg_addr,
    output          we_cmd,
    output [NM-1:0] we_w,
    output [NM-1:0] we_b,
    output          we_n,
    output   [23:0] word
);

// Auxiliar Wires
    wire [NM-1:0] lane;

// Instances
    lane_dec #(
        .NM(NM),
        .IB(24)
    ) u_lane (
        .idx(cfg_addr),
        .lane(lane),
        .word(word)
    );

// Decode
    assign we_cmd = cfg_we && cfg_sel == 2'd0;
    assign we_w   = {NM{cfg_we && cfg_sel == 2'd1}} & lane;
    assign we_b   = {NM{cfg_we && cfg_sel == 2'd2}} & lane;
    assign we_n   = cfg_we && cfg_sel == 2'd3;

endmodule
