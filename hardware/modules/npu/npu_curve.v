`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_curve
// Author:      Arthur Araújo Martins
// Date:        2026-12-30
//
// Description: One curve of the NPU (sigmoid, tanh) on NM lanes: a curve
//              (hardware/modules/common/curve.v) per lane, all with the
//              same table. Lane m reads y_in at [m*IB +: IB] and writes y
//              at [m*XB +: XB]; npu_act chooses, layer by layer, whether y
//              is the output. Combinational.
// ======================================================================== //
module npu_curve #(
    parameter NM     = 1,               // lanes
    parameter IB     = 16,              // input bits
    parameter XB     = 16,              // output bits
    parameter IXB    = 1,               // the curve: index bits, bits dropped,
    parameter D      = 0,               // bits of an entry, top, mirror and
    parameter TW     = 1,               // table (curve.v)
    parameter TOP    = 0,
    parameter MIRROR = 0,
    parameter [(1<<IXB)*TW-1:0] TABLE = 0
)(
    input  [NM*IB-1:0] y_in,
    output [NM*XB-1:0] y
);

// Instances
    genvar m;
    generate for (m = 0; m < NM; m = m + 1) begin : g_lane
        curve #(
            .IB(IB),
            .YB(XB),
            .IXB(IXB),
            .D(D),
            .TW(TW),
            .TOP(TOP),
            .MIRROR(MIRROR),
            .TABLE(TABLE)
        ) u_curve (
            .v(y_in[m*IB +: IB]),
            .y(y[m*XB +: XB])
        );
    end endgenerate

endmodule
