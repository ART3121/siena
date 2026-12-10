`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: dense_pipe
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Pipeline registers of the dense layer.
//                stage 1  the weights leave the memory with the NP inputs
//                         (x1): v1 enables the MACs, first1 starts a new sum
//                stage 2  after the last term of group g2 the accumulators
//                         hold the whole sums (done2)
//              drain is 1 while either stage still holds work, so the layer
//              takes no new input. The valid bits have synchronous reset;
//              the data registers do not need it.
// ======================================================================== //
module dense_pipe #(
    parameter NP = 1,                   // inputs per cycle
    parameter XB = 16,                  // input bits
    parameter GB = 1,                   // group bits
    parameter KB = 1                    // cycle-in-group bits
)(
    input                    clk,
    input                    rst,
    input                    busy,
    input           [KB-1:0] k,
    input                    last_k,
    input           [GB-1:0] g,
    input        [NP*XB-1:0] x_cur,
    output reg               v1,
    output reg               first1,
    output reg      [GB-1:0] g1,
    output reg   [NP*XB-1:0] x1,
    output reg               done2,
    output reg      [GB-1:0] g2,
    output                   drain
);

    reg last1;

// Stage 1
    always @(posedge clk) begin
        v1     <= rst ? 1'b0 : busy;
        first1 <= (k == 0);
        last1  <= last_k;
        g1     <= g;
        x1     <= x_cur;
    end

// Stage 2
    always @(posedge clk) begin
        done2 <= rst ? 1'b0 : v1 & last1;
        g2    <= g1;
    end

    assign drain = v1 | done2;

endmodule
