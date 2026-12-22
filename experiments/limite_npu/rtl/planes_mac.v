`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_mac
// Description: One output of the NPU with marks when the weight comes whole:
//              one product per cycle, registered, and the sum. Fits a DSP
//              block of Cyclone V, accumulator included.
// ======================================================================== //
module planes_mac #(
    parameter XB = 18,                  // bits of x, signed
    parameter WB = 16,                  // bits of w, signed
    parameter AB = 40                   // bits of acc
)(
    input                      clk,
    input                      en,
    input                      clr,
    input      signed [WB-1:0] w,
    input      signed [XB-1:0] x,
    output reg signed [AB-1:0] acc
);
    (* multstyle = "dsp" *) reg signed [XB+WB-1:0] p;
    reg en_p;

    always @(posedge clk) begin
        p    <= x * w;
        en_p <= en;
        if (clr)       acc <= {AB{1'b0}};
        else if (en_p) acc <= acc + p;
    end

endmodule
