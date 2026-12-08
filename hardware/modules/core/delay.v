`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: delay
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: W bits delayed D cycles, in a chain of registers cleared by
//              reset. With D = 0 the output is the input.
// ======================================================================== //
module delay #(
    parameter W = 1,                    // bits
    parameter D = 1                     // cycles
)(
    input          clk,
    input          rst,
    input  [W-1:0] d,
    output [W-1:0] q
);

    generate if (D == 0) begin : g_wire
        assign q = d;
    end else begin : g_regs
        reg [D*W-1:0] chain;
        integer i;
        always @(posedge clk) begin
            if (rst) begin
                chain <= {(D*W){1'b0}};
            end else begin
                chain[W-1:0] <= d;
                for (i = 1; i < D; i = i + 1)
                    chain[i*W +: W] <= chain[(i-1)*W +: W];
            end
        end
        assign q = chain[(D-1)*W +: W];
    end endgenerate

endmodule
