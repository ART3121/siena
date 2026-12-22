`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_rom
// Description: Weight digits, L per word, SL slices side by side in a memory
//              of 2**DA rows: word n is slice n >> DA of row n % 2**DA. With
//              2**DA x 5 (or x 10) blocks every bit of the blocks is used.
//              Two cycles: the memory, then the slice chosen by a registered
//              copy of the high address bits.
// ======================================================================== //
module planes_rom #(
    parameter L  = 1,                   // digits per word
    parameter SL = 40,                  // slices
    parameter WA = 17,                  // address bits
    parameter DA = 11,                  // bits of a row address
    parameter FILE = "",
    parameter MB = 1,                   // bits of an entry of MAP
    parameter [(MB<<(WA-DA))-1:0] MAP = 0   // slice of each code
)(
    input               clk,
    input      [WA-1:0] addr,
    output reg  [L-1:0] w
);
    reg [SL*L-1:0] mem [0:(1<<DA)-1];
    reg [SL*L-1:0] row;
    generate if (FILE != "") begin : g_init
        initial $readmemh(FILE, mem);
    end endgenerate

    always @(posedge clk) row <= mem[addr[DA-1:0]];

    generate if (SL > 1) begin : g_mux
        reg [WA-DA-1:0] s;
        wire [(L<<(WA-DA))-1:0] by_code;
        genvar c;
        for (c = 0; c < (1 << (WA - DA)); c = c + 1) begin : g_code
            assign by_code[c*L +: L] = row[MAP[c*MB +: MB]*L +: L];
        end
        always @(posedge clk) begin
            s <= addr[WA-1:DA];
            w <= by_code[s*L +: L];
        end
    end else begin : g_one
        always @(posedge clk) w <= row;
    end endgenerate

endmodule
