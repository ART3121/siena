`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_lane
// Description: One output of the bit-plane NPU. The weight comes one digit
//              per plane, least significant first, and a digit is +1 (w = 1)
//              or -1 (w = 0):
//                acc <= (sh ? acc >>> 1 : acc) + (w ? x : -x)
//              x enters G bits above the bottom of acc. A right shift at the
//              start of each plane, with the bits that fall out dropped, is
//              exact: floor(floor(a / 2) + b) / 2 is floor((a + 2b) / 4), so
//              acc ends as the floor of the whole sum, in a register that
//              never holds the weight's bits. One half ALM per bit on
//              Cyclone V: the two operands use 5 distinct signals (sh, w,
//              acc[i], acc[i+1], x[i]).
// ======================================================================== //
module planes_lane #(
    parameter XB = 18,                  // bits of x, signed
    parameter AB = 28,                  // bits of acc
    parameter G  = 3                    // bits of acc below x
)(
    input                      clk,
    input                      en,
    input                      sh,
    input                      clr,
    input                      w,
    input             [XB-1:0] x,
    output reg signed [AB-1:0] acc
);
    wire signed   [AB-1:0] a  = sh ? {acc[AB-1], acc[AB-1:1]} : acc;
    wire signed [AB-G-1:0] b  = {{(AB-G-XB){x[XB-1]}}, x} ^ {(AB-G){~w}};
    wire        [AB-G-1:0] hi = a[AB-1:G] + b + {{(AB-G-1){1'b0}}, ~w};

    generate if (G > 0) begin : g_low
        always @(posedge clk) begin
            if (clr)     acc <= {AB{1'b0}};
            else if (en) acc <= {hi, a[G-1:0]};
        end
    end else begin : g_none
        always @(posedge clk) begin
            if (clr)     acc <= {AB{1'b0}};
            else if (en) acc <= hi;
        end
    end endgenerate

endmodule
