`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: ram
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Memory with one write port and one read port. The read is
//              registered: the data of the address set in one cycle comes
//              out in the next. Reading and writing the same address in the
//              same cycle returns the old word.
//              A word has LANES lanes of WIDTH bits, each with its own
//              write enable: one lane or all of them can be written.
//              With INIT_FILE the memory starts with the contents of the
//              .hex (one whole word per line) and is a single memory; with
//              no write it is a ROM. With no INIT_FILE each lane is a
//              separate memory: an FPGA memory block has a single write
//              enable, and with the lanes together synthesis spends too
//              many blocks to give each one its own (seen in Yosys,
//              results/sintese.md).
// ======================================================================== //
module ram #(
    parameter WIDTH     = 16,
    parameter LANES     = 1,
    parameter DEPTH     = 256,
    parameter INIT_FILE = ""
)(
    input                         clk,
    input             [LANES-1:0] we,
    input      [$clog2(DEPTH)-1:0] waddr,
    input       [LANES*WIDTH-1:0] wdata,
    input      [$clog2(DEPTH)-1:0] raddr,
    output      [LANES*WIDTH-1:0] rdata
);

    genvar l;
    generate
        if (INIT_FILE != "") begin : g_whole
            reg [LANES*WIDTH-1:0] mem [0:DEPTH-1];
            reg [LANES*WIDTH-1:0] rd_q;

            initial $readmemh(INIT_FILE, mem);

            for (l = 0; l < LANES; l = l + 1) begin : g_lane
                always @(posedge clk)
                    if (we[l]) mem[waddr][l*WIDTH +: WIDTH] <= wdata[l*WIDTH +: WIDTH];
            end

            always @(posedge clk) rd_q <= mem[raddr];
            assign rdata = rd_q;
        end else begin : g_split
            for (l = 0; l < LANES; l = l + 1) begin : g_lane
                reg [WIDTH-1:0] mem [0:DEPTH-1];
                reg [WIDTH-1:0] rd_q;

                always @(posedge clk) begin
                    if (we[l]) mem[waddr] <= wdata[l*WIDTH +: WIDTH];
                    rd_q <= mem[raddr];
                end

                assign rdata[l*WIDTH +: WIDTH] = rd_q;
            end
        end
    endgenerate

endmodule
