`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_act
// Author:      Arthur Araújo Martins
// Date:        2026-12-19
//
// Description: The activations past ReLU, after requant, on NM lanes; the
//              arithmetic of siena/reference.py:
//                leaky  a negative value is shifted right by `leak` bits,
//                       a leaky ReLU of slope 2**-leak (0: no shift)
//                       then the value saturates at XB bits
//                clip   the value is limited to the range number `clip` of
//                       the table (0: no limit): ReLU6, hard tanh, hard
//                       sigmoid
//              requant saturates at IB = XB plus the largest shift, not at
//              XB: a leaky ReLU takes the value before it saturates, and a
//              value past IB bits saturates at XB anyway after the shift.
//              With curves IB is also at least what each one needs to
//              keep past its table every value that was (curve.v).
//              The table is fixed at synthesis: range i (1..NC) is LO and
//              HI at [(i-1)*XB +: XB]. The command carries leak and clip
//              for each layer (siena/npu_compiler.py).
//                curve  with NV > 0, the output of curve number `curve`
//                       (1..NV) takes the place of all that: y_curve holds
//                       the NV curves (npu_curve, sigmoid or tanh), curve
//                       i at [(i-1)*NM*XB +: NM*XB]; 0 is no curve
//              Combinational.
// ======================================================================== //
module npu_act #(
    parameter NM = 1,                   // lanes
    parameter XB = 16,                  // output bits
    parameter IB = 16,                  // input bits: XB plus the largest shift
    parameter LB = 1,                   // bits of the leaky shift
    parameter CB = 1,                   // bits of the clip range number
    parameter NC = 1,                   // clip ranges in the table
    parameter [NC*XB-1:0] LO = 0,       // the low ends, range i at [(i-1)*XB +: XB]
    parameter [NC*XB-1:0] HI = 0,       // the high ends
    parameter NV = 0,                   // curves (0: none)
    parameter VB = 1                    // bits of the curve number
)(
    input  [NM*IB-1:0] y_in,
    input     [LB-1:0] leak,
    input     [CB-1:0] clip,
    input     [VB-1:0] curve,
    input  [(NV > 0 ? NV : 1)*NM*XB-1:0] y_curve,
    output [NM*XB-1:0] y
);
    localparam signed [IB-1:0] Y_MAX =  (1 <<< (XB - 1)) - 1;
    localparam signed [IB-1:0] Y_MIN = -(1 <<< (XB - 1));
    localparam NT = 1 << CB;

// The clip table: entry 0, and any past NC, is the whole range
    wire signed [XB-1:0] lo_t [0:NT-1];
    wire signed [XB-1:0] hi_t [0:NT-1];

    genvar i, m, n;
    generate for (i = 0; i < NT; i = i + 1) begin : g_table
        if (i == 0 || i > NC) begin : g_none
            assign lo_t[i] = Y_MIN[XB-1:0];
            assign hi_t[i] = Y_MAX[XB-1:0];
        end else begin : g_range
            assign lo_t[i] = LO[(i-1)*XB +: XB];
            assign hi_t[i] = HI[(i-1)*XB +: XB];
        end
    end endgenerate

    wire signed [XB-1:0] lo = lo_t[clip];
    wire signed [XB-1:0] hi = hi_t[clip];

// Lanes
    generate for (m = 0; m < NM; m = m + 1) begin : g_lane
        wire signed [IB-1:0] v = y_in[m*IB +: IB];
        wire signed [IB-1:0] l = (v < 0) ? (v >>> leak) : v;
        wire signed [XB-1:0] s = (l > Y_MAX) ? Y_MAX[XB-1:0] :
                                 (l < Y_MIN) ? Y_MIN[XB-1:0] : l[XB-1:0];
        wire signed [XB-1:0] c = (s < lo) ? lo : (s > hi) ? hi : s;
        if (NV == 0) begin : g_no_curve
            assign y[m*XB +: XB] = c;
        end else begin : g_curve
            wire [XB-1:0] cv [0:(1<<VB)-1];
            for (n = 0; n < (1 << VB); n = n + 1) begin : g_sel
                if (n == 0 || n > NV) begin : g_none
                    assign cv[n] = c;
                end else begin : g_one
                    assign cv[n] = y_curve[((n-1)*NM + m)*XB +: XB];
                end
            end
            assign y[m*XB +: XB] = cv[curve];
        end
    end endgenerate

endmodule
