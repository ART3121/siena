`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: dense_seq
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Sequencer of the dense layer. After an accepted input it
//              walks the NC cycles of each of the NG output groups: k is the
//              cycle within the group, g the group and addr = g * NC + k the
//              weight memory address. The layer takes an input only when it
//              is idle: not counting, not draining the pipeline (drain) and
//              with no output waiting (out_valid). Synchronous reset.
// ======================================================================== //
module dense_seq #(
    parameter NC = 32,                  // cycles per group
    parameter NG = 5,                   // output groups
    parameter KB = 5,                   // bits of k
    parameter GB = 3,                   // bits of g
    parameter EB = 8                    // bits of addr
)(
    input               clk,
    input               rst,
    input               in_valid,
    input               drain,
    input               out_valid,
    output              in_ready,
    output              accept,
    output reg          busy,
    output reg [KB-1:0] k,
    output reg [GB-1:0] g,
    output reg [EB-1:0] addr,
    output              last_k
);

// Auxiliar Wires
    wire last_g = ({1'b0, g} == NG - 1);       // the extra bit covers NG a power of 2

    assign last_k   = ({1'b0, k} == NC - 1);
    assign in_ready = ~busy & ~drain & ~out_valid;
    assign accept   = in_valid & in_ready;

// Counters
    always @(posedge clk) begin
        if (rst) begin
            busy <= 1'b0;
        end else if (accept) begin
            busy <= 1'b1;
            k    <= {KB{1'b0}};
            g    <= {GB{1'b0}};
            addr <= {EB{1'b0}};
        end else if (busy) begin
            addr <= addr + 1'b1;
            k    <= last_k ? {KB{1'b0}} : k + 1'b1;
            if (last_k) begin
                g <= g + 1'b1;
                if (last_g) busy <= 1'b0;
            end
        end
    end

endmodule
