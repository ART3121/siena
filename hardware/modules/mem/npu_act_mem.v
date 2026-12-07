`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_act_mem
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Activation memory of the NPU, in two halves: each layer
//              reads half and writes the other, and the halves swap roles at
//              every layer. Activation n is in word n / NM, lane n % NM.
//                write  during LOAD the network inputs (recv, x_data at
//                       index cnt); then each finished group of NM results
//                       (sum_done, sat) at word wr of the other half, in
//                       sequence over all positions of the layer
//                read   activation rd of half, delivered on a one cycle
//                       later
// ======================================================================== //
module npu_act_mem #(
    parameter NM = 1,                   // lanes per word
    parameter XB = 14,                  // activation bits
    parameter KB = 6                    // bits of an activation index
)(
    input              clk,
    input              start,
    input              recv,
    input     [KB-1:0] cnt,
    input     [XB-1:0] x_data,
    input              sum_done,
    input  [NM*XB-1:0] sat,
    input              half,
    input     [KB-1:0] rd,
    output    [XB-1:0] a
);

    localparam MB = (NM > 1) ? $clog2(NM) : 1;  // bits of a lane index
    localparam GB = KB - $clog2(NM);            // bits of a word in one half

// Auxiliar Wires
    wire    [NM-1:0] cnt_lane;
    wire    [KB-1:0] cnt_word;
    wire    [NM-1:0] rd_lane;
    wire    [KB-1:0] rd_word;
    wire [NM*XB-1:0] act;

// Auxiliar Registers
    reg     [GB-1:0] wr;                        // word of the next group of results
    reg     [MB-1:0] rd_lane1;                  // lane of the activation read, one cycle later

    always @(posedge clk) begin
        if      (start)    wr <= {GB{1'b0}};
        else if (sum_done) wr <= wr + 1'b1;
        rd_lane1 <= rd[MB-1:0];
    end

    assign a = act[((NM > 1) ? rd_lane1 : {MB{1'b0}})*XB +: XB];

// Instances
    lane_dec #(
        .NM(NM),
        .IB(KB)
    ) u_cnt_lane (
        .idx(cnt),
        .lane(cnt_lane),
        .word(cnt_word)
    );

    lane_dec #(
        .NM(NM),
        .IB(KB)
    ) u_rd_lane (
        .idx(rd),
        .lane(rd_lane),
        .word(rd_word)
    );

    ram #(
        .WIDTH(XB),
        .LANES(NM),
        .DEPTH(2 * (1 << KB) / NM)
    ) u_ram (
        .clk(clk),
        .we(recv ? cnt_lane : {NM{sum_done}}),
        .waddr(recv ? {1'b0, cnt_word[GB-1:0]} : {~half, wr}),
        .wdata(recv ? {NM{x_data}} : sat),
        .raddr({half, rd_word[GB-1:0]}),
        .rdata(act)
    );

endmodule
