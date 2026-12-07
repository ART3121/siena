`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: dense
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Dense layer with NM MACs of NP products per cycle:
//                y[j] = sat(relu((bias[j] + sum of w[j][k] * x[k]) >>> SHIFT))
//              The arithmetic is that of tools/densa.py, and the result must
//              match it bit for bit for any NM.
//
//              NM and NP are the multiplier knob: the layer has NM * NP.
//              The NM MACs work in parallel, each on the sum of one output:
//              in group g, MAC m computes output g * NM + m. Each MAC adds
//              NP products per cycle over the same NP inputs. There are
//              NG = ceil(NO / NM) groups of NC = ceil(NI / NP) cycles. With
//              NM = NP = 1 a single multiplier walks the NI * NO products;
//              with NM = NO and NP = NI, the whole layer takes one cycle.
//              Where NM does not divide NO or NP does not divide NI, the
//              leftover weights are zero.
//
//              Interface, on both sides: data, valid and ready. The input is
//              accepted in the cycle where in_valid and in_ready are both 1
//              and is stored inside: x may change afterwards. The output is
//              valid while out_valid is 1 and is delivered in the cycle where
//              out_ready is also 1. The layer takes another input only after
//              delivering its output.
//
//              Timing: NC * NG + 3 cycles from the accepted input to
//              out_valid.
//                cycle t      the counter sets address g * NC + k on the
//                             weight memory
//                cycle t + 1  the NM * NP weights leave the memory with the
//                             NP inputs (x1); the MACs accumulate; the group
//                             goes to the bias memory
//                cycle t + 2  after the last term of a group the
//                             accumulators are post-processed with the
//                             group's biases and stored in y
//              The stored input rotates NP positions per cycle, so each
//              cycle's inputs always come from the same place, with no
//              multiplexer, and after NC cycles it is back at the start for
//              the next group. Each output j knows its group (j / NM) and its
//              MAC (j % NM) at elaboration: there is no index arithmetic in
//              the circuit. A group follows the previous one with no idle
//              cycle: its first term enters the MACs with clr.
//
//              Memories (written by tools/gera_dedicado.py):
//                WEIGHTS_FILE  NG * NC words of NM * NP * WB bits; word
//                              g * NC + k holds w[g * NM + m][k * NP + p] at
//                              (m * NP + p) * WB
//                BIAS_FILE     NG words of NM * AB bits; word g holds the
//                              biases of outputs g * NM + m, MAC 0 in the low
//                              bits, zeros where there is no output
// ======================================================================== //
module dense #(
    parameter NI           = 32,        // inputs
    parameter NO           = 5,         // outputs
    parameter NM           = 1,         // MACs in parallel, 1 to NO
    parameter NP           = 1,         // products per cycle in each MAC, 1 to NI
    parameter XB           = 16,        // input bits
    parameter WB           = 16,        // weight bits
    parameter AB           = 40,        // accumulator bits
    parameter YB           = 16,        // output bits
    parameter SHIFT        = 10,        // bits dropped from the accumulator
    parameter RELU         = 0,
    parameter WEIGHTS_FILE = "",
    parameter BIAS_FILE    = ""
)(
    input                    clk,
    input                    rst,
    input        [NI*XB-1:0] x,         // x[k] in x[k*XB +: XB]
    input                    in_valid,
    output                   in_ready,
    output reg   [NO*YB-1:0] y,         // y[j] in y[j*YB +: YB]
    output reg               out_valid,
    input                    out_ready
);

    localparam NG = (NO + NM - 1) / NM;         // output groups
    localparam NC = (NI + NP - 1) / NP;         // cycles per group
    localparam KB = (NC > 1) ? $clog2(NC) : 1;
    localparam GB = (NG > 1) ? $clog2(NG) : 1;
    localparam EB = (NC * NG > 1) ? $clog2(NC * NG) : 1;

// Sequencer: walks the NC cycles of each of the NG groups
    reg                busy;
    reg       [KB-1:0] k;                       // cycle within the group
    reg       [GB-1:0] g;                       // group
    reg       [EB-1:0] addr;                    // g * NC + k
    reg [NC*NP*XB-1:0] x_reg;                   // stored input, zero-padded to NC * NP

    wire [NC*NP*XB-1:0] x_rot;                  // x_reg with the next cycle's inputs at the bottom

    generate
        if (NC > 1) begin : g_rot
            assign x_rot = {x_reg[NP*XB-1:0], x_reg[NC*NP*XB-1:NP*XB]};
        end else begin : g_fix
            assign x_rot = x_reg;
        end
    endgenerate

    wire drain;                                 // from the end of the count until the last group is stored
    wire accept = in_valid & in_ready;
    wire last_k = ({1'b0, k} == NC - 1);        // the extra bit covers NC a power of 2
    wire last_g = ({1'b0, g} == NG - 1);

    assign in_ready = ~busy & ~drain & ~out_valid;

    always @(posedge clk) begin
        if (rst) begin
            busy  <= 1'b0;
        end else if (accept) begin
            busy  <= 1'b1;
            x_reg <= {{(NC*NP-NI)*XB{1'b0}}, x};
            k     <= {KB{1'b0}};
            g     <= {GB{1'b0}};
            addr  <= {EB{1'b0}};
        end else if (busy) begin
            addr  <= addr + 1'b1;
            x_reg <= x_rot;
            k     <= last_k ? {KB{1'b0}} : k + 1'b1;
            if (last_k) begin
                g <= g + 1'b1;
                if (last_g) busy <= 1'b0;
            end
        end
    end

// Cycle t + 1: weights and inputs reach the MACs
    wire [NM*NP*WB-1:0] w;

    rom #(
        .WIDTH(NM * NP * WB),
        .DEPTH(NC * NG),
        .INIT_FILE(WEIGHTS_FILE)
    ) u_weights (
        .clk(clk),
        .addr(addr),
        .data(w)
    );

    reg             v1;
    reg             first1;
    reg             last1;
    reg    [GB-1:0] g1;
    reg [NP*XB-1:0] x1;

    always @(posedge clk) begin
        v1     <= rst ? 1'b0 : busy;
        first1 <= (k == 0);
        last1  <= last_k;
        g1     <= g;
        x1     <= x_reg[NP*XB-1:0];
    end

// Cycle t + 2: bias, shift, ReLU and saturation
    reg          done2;                         // the accumulators hold the whole sums of group g2
    reg [GB-1:0] g2;

    always @(posedge clk) begin
        done2 <= rst ? 1'b0 : v1 & last1;
        g2    <= g1;
    end

    wire [NM*AB-1:0] bias;                      // the biases of group g2

    rom #(
        .WIDTH(NM * AB),
        .DEPTH(NG),
        .INIT_FILE(BIAS_FILE)
    ) u_bias (
        .clk(clk),
        .addr(g1),
        .data(bias)
    );

    localparam signed [AB-1:0] Y_MAX =  (1 <<< (YB - 1)) - 1;
    localparam signed [AB-1:0] Y_MIN = -(1 <<< (YB - 1));

    wire [NM*YB-1:0] sat;                       // MAC m's output in sat[m*YB +: YB]

    genvar m;
    generate for (m = 0; m < NM; m = m + 1) begin : g_mac
        wire signed [AB-1:0] acc;

        mac_par #(
            .NP(NP),
            .XB(XB),
            .WB(WB),
            .AB(AB)
        ) u_mac (
            .clk(clk),
            .clr(v1 & first1),
            .en(v1),
            .x(x1),
            .w(w[m*NP*WB +: NP*WB]),
            .acc(acc)
        );

        wire signed [AB-1:0] biased  = acc + $signed(bias[m*AB +: AB]);
        wire signed [AB-1:0] shifted = biased >>> SHIFT;
        wire signed [AB-1:0] activ   = (RELU != 0 && shifted < 0) ? {AB{1'b0}} : shifted;

        assign sat[m*YB +: YB] = (activ > Y_MAX) ? Y_MAX[YB-1:0] :
                                 (activ < Y_MIN) ? Y_MIN[YB-1:0] : activ[YB-1:0];
    end endgenerate

    assign drain = v1 | done2;

// Output j belongs to group j / NM and to MAC j % NM
    genvar j;
    generate for (j = 0; j < NO; j = j + 1) begin : g_out
        always @(posedge clk)
            if (done2 && g2 == j / NM) y[j*YB +: YB] <= sat[(j % NM)*YB +: YB];
    end endgenerate

    always @(posedge clk) begin
        if      (rst)                     out_valid <= 1'b0;
        else if (done2 && g2 == NG - 1)   out_valid <= 1'b1;
        else if (out_ready)               out_valid <= 1'b0;
    end

endmodule
