`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_lanes_sparse
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The single MAC of the NPU in sparse form: only nonzero
//              weights are in memory, each word with the weight, the index
//              of its activation (rd) and a mark on the last weight of the
//              output.
//                cycle t + 1  the word leaves the memory (vs); rd goes to the
//                             activation memory
//                cycle t + 2  the activation arrives and meets the stored
//                             weight in the MAC (v2)
//              stop marks the last word of the layer. js counts the outputs
//              and vps their bias word, reset in LOAD. sum_done marks the
//              cycle an output's sum is whole. The valid bits have
//              synchronous reset.
// ======================================================================== //
module npu_lanes_sparse #(
    parameter XB = 14,                  // activation bits
    parameter WB = 16,                  // weight bits
    parameter AB = 40,                  // accumulator bits
    parameter KB = 6,                   // bits of an activation index
    parameter VB = 8                    // bits of a bias address
)(
    input                clk,
    input                rst,
    input                run,
    input                load,
    input                start,
    input       [KB-1:0] ng_m1,
    input     [WB+KB:0]  w,
    input       [XB-1:0] a,
    output      [AB-1:0] acc,
    output      [KB-1:0] rd,
    output      [VB-1:0] bias_addr,
    output               sum_done,
    output               stop
);

    // cycle t + 1
    reg          vs;
    reg          firsts;
    reg [KB-1:0] js;
    reg [VB-1:0] vps;
    reg [VB-1:0] vps2;
    // cycle t + 2
    reg          v2;
    reg          first2;
    reg          last2;
    reg [WB-1:0] w2;
    reg          done3;

// Auxiliar Wires
    wire lasts = w[WB+KB];

    assign rd        = w[WB +: KB];
    assign stop      = vs & lasts & (js == ng_m1);
    assign bias_addr = vps2;
    assign sum_done  = done3;

// Stage registers
    always @(posedge clk) begin
        vs <= rst ? 1'b0 : run & ~stop;
        if (start) begin
            js     <= {KB{1'b0}};
            firsts <= 1'b1;
        end else if (vs) begin
            firsts <= lasts;
            if (lasts) js <= js + 1'b1;
        end
        if      (load)       vps <= {VB{1'b0}};
        else if (vs & lasts) vps <= vps + 1'b1;
        vps2   <= vps;
        v2     <= rst ? 1'b0 : vs;
        first2 <= firsts;
        last2  <= lasts;
        w2     <= w[WB-1:0];
        done3  <= rst ? 1'b0 : v2 & last2;
    end

// Instances
    mac #(
        .XB(XB),
        .WB(WB),
        .AB(AB)
    ) u_mac (
        .clk(clk),
        .clr(v2 & first2),
        .en(v2),
        .x(a),
        .w(w2),
        .acc(acc)
    );

endmodule
