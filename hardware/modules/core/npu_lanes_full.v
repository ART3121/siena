`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_lanes_full
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The NM MACs of the NPU in full form. One cycle after the
//              address generator, the NM weights and the activation a reach
//              the MACs (v1); MAC m computes the sum of output g * NM + m over
//              the same activation. An activation read in the padding enters
//              as zero (zero_x). sum_done marks the cycle the accumulators
//              hold the whole sums of a group, and bias_addr is that group's
//              bias word. The valid bits have synchronous reset.
// ======================================================================== //
module npu_lanes_full #(
    parameter NM = 1,                   // MACs
    parameter XB = 14,                  // activation bits
    parameter WB = 16,                  // weight bits
    parameter AB = 40,                  // accumulator bits
    parameter KB = 6,                   // bits of an activation index
    parameter VB = 8                    // bits of a bias address
)(
    input              clk,
    input              rst,
    input              run,
    input     [KB-1:0] k,
    input              last_k,
    input     [VB-1:0] vp,
    input  [NM*WB-1:0] w,
    input     [XB-1:0] a,
    input              zero_x,
    output [NM*AB-1:0] acc,
    output    [VB-1:0] bias_addr,
    output             sum_done
);

    reg          v1;
    reg          first1;
    reg          last1;
    reg [VB-1:0] vp1;
    reg          done2;

// Stage registers
    always @(posedge clk) begin
        v1     <= rst ? 1'b0 : run;
        first1 <= (k == 0);
        last1  <= last_k;
        vp1    <= vp;
        done2  <= rst ? 1'b0 : v1 & last1;
    end

    assign bias_addr = vp1;
    assign sum_done  = done2;

// Auxiliar Wires
    wire [XB-1:0] a_mac = zero_x ? {XB{1'b0}} : a;

// Instances
    genvar m;
    generate for (m = 0; m < NM; m = m + 1) begin : g_mac
        mac #(
            .XB(XB),
            .WB(WB),
            .AB(AB)
        ) u_mac (
            .clk(clk),
            .clr(v1 & first1),
            .en(v1),
            .x(a_mac),
            .w(w[m*WB +: WB]),
            .acc(acc[m*AB +: AB])
        );
    end endgenerate

endmodule
