`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: weights_rice_serial
// Author:      Arthur Araújo Martins
// Date:        2026-12-09
//
// Description: The same as weights_rice (the same stream, table and
//              ports), decoded one bit per cycle: the word in use is a
//              shift register that gives its top bit and moves left, so
//              no bit position is ever selected, and the next word waits
//              in the output register of the memory itself (the address
//              stays until that word is used). Less logic, more cycles: a
//              weight takes as many cycles as the bits of its code.
//              compress_weights with decode_bits = 1 (siena/rice.py).
//              Measured in experiments/compressao_pesos/.
// ======================================================================== //
module weights_rice_serial #(
    parameter WB          = 20,         // weight bits
    parameter WW          = 20,         // stream word bits
    parameter DEPTH       = 1024,       // stream words
    parameter LN          = 8,          // layer table entries
    parameter LB          = 3,          // bits of a layer index
    parameter QE          = 8,          // ones of the escape prefix
    parameter CH          = 1,          // not used: one bit per cycle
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
    localparam CW = $clog2(WW + 1);
    localparam QW = $clog2(QE + 1);
    localparam S_PRE = 1'b0, S_BITS = 1'b1;

// Layer table: k and the first word of each layer
    reg [5+AW-1:0] table_mem [0:LN-1];
    generate if (TABLE_FILE != "") begin : g_table     // Yosys elaborates the defaults too
        initial $readmemh(TABLE_FILE, table_mem);
    end endgenerate
    wire [5+AW-1:0] entry = table_mem[layer];

// Stream ROM: rd is word addr when rv
    reg  [AW-1:0] addr;
    reg           rv;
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

// The bits: sr holds cnt of them, top first; then comes rd
    reg [WW-1:0] sr;
    reg [CW-1:0] cnt;

    wire in_sr = (cnt != {CW{1'b0}});
    wire b     = in_sr ? sr[WW-1] : rd[WW-1];

// Decoder
    reg          st;
    reg [QW-1:0] q;                     // ones of the prefix so far
    reg    [4:0] k;
    reg    [4:0] left;                  // bits still to read in S_BITS
    reg [WB-1:0] r;
    reg [WB-1:0] o;                     // the weight ready
    reg          o_v;

    wire [WB-1:0] r_n = {r[WB-2:0], b};
    wire          fin = (st == S_PRE) ? (~b & (k == 5'd0)) : (left == 5'd1);
    wire [WB-1:0] u   = (st == S_PRE) ? {{(WB-QW){1'b0}}, q} : r_n;
    wire          go  = (in_sr | rv) & ~(fin & o_v & ~take) & ~restart;
    wire          use_rd = go & ~in_sr;

    assign ok = o_v;

    always @(posedge clk) begin
        if (rst | restart) begin
            addr  <= entry[AW-1:0];
            k     <= entry[5+AW-1:AW];
            rv    <= 1'b0;
            cnt   <= {CW{1'b0}};
            st    <= S_PRE;
            q     <= {QW{1'b0}};
        end else begin
            rv <= ~use_rd;              // a new address: its word comes out next cycle
            if (use_rd) addr <= addr + 1'b1;
            if (go) begin
                if (in_sr) begin
                    sr  <= sr << 1;
                    cnt <= cnt - 1'b1;
                end else begin
                    sr  <= rd << 1;
                    cnt <= WW - 1;
                end
                if (st == S_PRE) begin
                    if (b & (q == QE - 1)) begin
                        st   <= S_BITS;
                        r    <= {WB{1'b0}};
                        left <= WB;
                        q    <= {QW{1'b0}};
                    end else if (b) begin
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
                    left <= left - 1'b1;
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
