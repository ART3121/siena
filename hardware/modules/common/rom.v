`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: rom
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Read-only memory loaded from a .hex file (one value per
//              line). The read is registered: the data of the address set
//              in one cycle comes out in the next, which is the form the
//              tools map to block RAM. With no INIT_FILE (the module
//              elaborated alone, with the default parameters) nothing is
//              read.
// ======================================================================== //
module rom #(
    parameter WIDTH     = 16,
    parameter DEPTH     = 256,
    parameter INIT_FILE = ""
)(
    input                                       clk,
    input      [(DEPTH > 1 ? $clog2(DEPTH) : 1)-1:0] addr,
    output reg signed                [WIDTH-1:0] data
);

// Memory
    reg [WIDTH-1:0] mem [0:DEPTH-1];

    generate if (INIT_FILE != "") begin : g_init
        initial $readmemh(INIT_FILE, mem);
    end endgenerate

// Registered read
    always @(posedge clk) data <= mem[addr];

endmodule
