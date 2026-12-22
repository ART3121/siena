`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_out
// Description: The value written to the activation memory from the sum of
//              the chosen lane, already without the negatives (the lane
//              clears them). A sum past XB bits does not become the largest
//              value: it keeps its low bits and gets its 3 high bits set,
//              so it stays in the top eighth of the range (3 LUTs in place
//              of one per bit). The reference model does the same.
// ======================================================================== //
module planes_out #(
    parameter L  = 1,
    parameter FB = 2,
    parameter AB = 28,
    parameter XB = 17
)(
    input  [L*AB-1:0] acc,
    input    [FB-1:0] f_lane,
    output   [XB-1:0] y
);
    wire [L-1:0] over;
    genvar l;
    generate for (l = 0; l < L; l = l + 1) begin : g_over
        assign over[l] = |acc[l*AB + XB +: AB - XB];
    end endgenerate

    generate if (L > 1) begin : g_mux
        localparam SB = $clog2(L);
        wire [SB-1:0] s = f_lane[SB-1:0];
        wire [XB-1:0] v = acc[s*AB +: XB];
        assign y = v | {{3{over[s]}}, {(XB-3){1'b0}}};
    end else begin : g_one
        assign y = acc[XB-1:0] | {{3{over[0]}}, {(XB-3){1'b0}}};
    end endgenerate

endmodule
