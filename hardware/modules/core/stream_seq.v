`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: stream_seq
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: The schedule of a stream layer: on start it runs the E =
//              NC * NG cycles of one sample, cycle k of group g, with
//              e = g * NC + k the address of the weight memory. The cycle
//              after start shows e = 0. A start in the last cycle of a
//              sample (E equal to the interval) begins the next one at once,
//              with no gap. A start in the middle of a sample would restart
//              it: the samples must come at least E cycles apart.
// ======================================================================== //
module stream_seq #(
    parameter NC = 1,                   // cycles per group
    parameter NG = 1,                   // groups
    parameter KB = 1,                   // bits of k
    parameter GB = 1,                   // bits of g
    parameter EB = 1                    // bits of e
)(
    input               clk,
    input               rst,
    input               start,
    output reg          busy,
    output reg [KB-1:0] k,
    output reg [GB-1:0] g,
    output reg [EB-1:0] e,
    output              first,
    output              last
);

    wire last_g = ({1'b0, g} == NG - 1);       // the extra bit covers NG a power of 2

    assign first = (k == 0);
    assign last  = ({1'b0, k} == NC - 1);

    always @(posedge clk) begin
        if (rst) begin
            busy <= 1'b0;
            k    <= {KB{1'b0}};
            g    <= {GB{1'b0}};
            e    <= {EB{1'b0}};
        end else if (start) begin
            busy <= 1'b1;
            k    <= {KB{1'b0}};
            g    <= {GB{1'b0}};
            e    <= {EB{1'b0}};
        end else if (busy) begin
            e <= e + 1'b1;
            k <= last ? {KB{1'b0}} : k + 1'b1;
            if (last) begin
                g <= g + 1'b1;
                if (last_g) busy <= 1'b0;
            end
        end
    end

endmodule
