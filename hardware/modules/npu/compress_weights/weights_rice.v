`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: weights_rice
// Author:      Arthur Araújo Martins
// Date:        2026-12-09
//
// Description: Weight memory of the serial NPU (1 MAC) with the weights
//              compressed without loss, Rice-coded, and decoded as the
//              NPU asks for them: compress_weights with decode_bits > 1.
//              siena/rice.py writes the stream and the layer table, and
//              siena/npu_writer.py puts this module in place of the
//              weight memory. Measured in experiments/compressao_pesos/.
//
//              The stream is a ROM of WW-bit words read MSB first. Each
//              layer starts on a word of its own; the layer table gives,
//              per layer, k and that word: {k[4:0], word}. A weight w is
//              coded as u = 2w (w >= 0) or -2w - 1 (w < 0), then:
//                q = u >> k < QE: q ones, a zero, the k low bits of u
//                otherwise:       QE ones, then u in WB bits
//              The prefix is read one bit per cycle, the rest CH bits per
//              cycle: a weight takes q + 1 + ceil(k / CH) cycles.
//
//              The NPU reads the weights of a layer in order, and a conv1D
//              goes back to the first one at every position. restart
//              starts again at the first weight of `layer`; take consumes
//              the weight ready (only with ok) and gives it on w in the
//              next cycle, like a memory read. While ok is low the NPU
//              waits.
// ======================================================================== //
module weights_rice #(
    parameter WB          = 20,         // weight bits
    parameter WW          = 20,         // stream word bits
    parameter DEPTH       = 1024,       // stream words
    parameter LN          = 8,          // layer table entries
    parameter LB          = 3,          // bits of a layer index
    parameter QE          = 8,          // ones of the escape prefix
    parameter CH          = 4,          // bits read per cycle after the prefix
    parameter MAX_DEPTH   = 0,          // see hardware/modules/common/ram.v
    parameter STREAM_FILE = "",
    parameter TABLE_FILE  = ""
)(
    input               clk,
    input               rst,
    input               restart,
    input      [LB-1:0] layer,
    input               take,
    output              ok,
    output reg [WB-1:0] w
);

    localparam AW = $clog2(DEPTH);
    localparam PW = $clog2(WW + 1);
    localparam QW = $clog2(QE + 1);
    localparam S_PRE = 1'b0, S_BITS = 1'b1;

// Layer table: k and the first word of each layer
    reg [5+AW-1:0] table_mem [0:LN-1];
    generate if (TABLE_FILE != "") begin : g_table     // Yosys elaborates the defaults too
        initial $readmemh(TABLE_FILE, table_mem);
    end endgenerate
    wire [5+AW-1:0] entry = table_mem[layer];

// Stream ROM
    reg  [AW-1:0] addr;                 // next word to read
    reg           pend;                 // a word arrives in this cycle
    wire [WW-1:0] rd;

    ram #(
        .WIDTH(WW),
        .LANES(1),
        .DEPTH(DEPTH),
        .INIT_FILE(STREAM_FILE),
        .MAX_DEPTH(MAX_DEPTH)
    ) u_stream (
        .clk(clk),
        .we(1'b0),
        .waddr({AW{1'b0}}),
        .wdata({WW{1'b0}}),
        .raddr(addr),
        .rdata(rd)
    );

// Words in hand: q0, then q1; pos bits of q0 already used
    reg [WW-1:0] q0, q1;
    reg    [1:0] nw;
    reg [PW-1:0] pos;

    wire [2*WW-1:0] win  = {q0, q1};
    wire      [6:0] have = (nw == 2'd0) ? 7'd0 : (nw == 2'd1) ? WW - pos : 2 * WW - pos;
    wire            bit1 = win[2*WW-1-pos];
    wire   [CH-1:0] chunk = win[2*WW-1-pos -: CH];

// Decoder
    reg          st;
    reg [QW-1:0] q;                     // ones of the prefix so far
    reg    [4:0] k;
    reg    [4:0] left;                  // bits still to read in S_BITS
    reg [WB-1:0] r;
    reg [WB-1:0] o;                     // the weight ready
    reg          o_v;

    wire    [4:0] n   = (left < CH) ? left : CH;
    wire    [4:0] need = (st == S_PRE) ? 5'd1 : n;
    wire [WB-1:0] r_n = (r << n) | (chunk >> (CH - n));
    wire          esc = (st == S_PRE) & bit1 & (q == QE - 1);
    wire          fin = (st == S_PRE) ? (~bit1 & (k == 5'd0)) : (left == n);
    wire [WB-1:0] u   = (st == S_PRE) ? {{(WB-QW){1'b0}}, q} : r_n;
    wire          go  = (have >= need) & ~(fin & o_v & ~take) & ~restart;

    wire [PW:0] pos_sum = pos + (go ? need : 5'd0);
    wire        pop     = (pos_sum >= WW);
    wire  [2:0] nw_next = nw + pend - pop;
    wire        issue   = ~restart & (nw_next < 3'd2);

    assign ok = o_v;

    always @(posedge clk) begin
        if (rst | restart) begin
            addr <= entry[AW-1:0];
            k    <= entry[5+AW-1:AW];
            pend <= 1'b0;
            nw   <= 2'd0;
            pos  <= {PW{1'b0}};
            st   <= S_PRE;
            q    <= {QW{1'b0}};
        end else begin
            case ({pop, pend})
                2'b01: begin
                    if (nw == 2'd0) q0 <= rd; else q1 <= rd;
                    nw <= nw + 1'b1;
                end
                2'b10: begin
                    q0 <= q1;
                    nw <= nw - 1'b1;
                end
                2'b11: begin
                    if (nw == 2'd1) q0 <= rd;
                    else begin
                        q0 <= q1;
                        q1 <= rd;
                    end
                end
                default: ;
            endcase
            pos  <= pop ? pos_sum - WW : pos_sum;
            pend <= issue;
            if (issue) addr <= addr + 1'b1;

            if (go) begin
                if (st == S_PRE) begin
                    if (esc) begin
                        st   <= S_BITS;
                        r    <= {WB{1'b0}};
                        left <= WB;
                        q    <= {QW{1'b0}};
                    end else if (bit1) begin
                        q <= q + 1'b1;
                    end else if (k != 5'd0) begin
                        st   <= S_BITS;
                        r    <= {{(WB-QW){1'b0}}, q};
                        left <= k;
                        q    <= {QW{1'b0}};
                    end else begin
                        q <= {QW{1'b0}};
                    end
                end else begin
                    r    <= r_n;
                    left <= left - n;
                    if (fin) st <= S_PRE;
                end
            end
        end
    end

// The weight: u back to w, held until taken
    always @(posedge clk) begin
        if (take) w <= o;
        if (rst | restart)
            o_v <= 1'b0;
        else if (go & fin) begin
            o   <= u[0] ? ~(u >> 1) : (u >> 1);
            o_v <= 1'b1;
        end else if (take)
            o_v <= 1'b0;
    end

endmodule
