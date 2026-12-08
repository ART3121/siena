`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: win_fifo
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Queue of input windows between the trigger, which can offer
//              a window every bunch crossing, and the processor, which takes
//              one every few hundred cycles. A window offered on push is
//              written in that cycle unless the queue is full; then it is
//              lost and drop marks the cycle. head is the oldest window
//              (show-ahead: valid while empty is 0), and pop removes it.
//              accept marks a window written. DEPTH is a power of 2.
//              Synchronous reset.
// ======================================================================== //
module win_fifo #(
    parameter WIDTH = 126,              // bits of one window
    parameter DEPTH = 8                 // windows held
)(
    input                    clk,
    input                    rst,
    input                    push,
    input        [WIDTH-1:0] din,
    input                    pop,
    output       [WIDTH-1:0] head,
    output                   empty,
    output                   full,
    output                   accept,
    output                   drop
);

    localparam AW = $clog2(DEPTH);

// Auxiliar Registers
    reg [WIDTH-1:0] mem [0:DEPTH-1];
    reg      [AW:0] wr_ptr;             // one bit more than the address: full and empty apart
    reg      [AW:0] rd_ptr;

// Auxiliar Wires
    wire do_pop = pop & ~empty;

    assign empty  = (wr_ptr == rd_ptr);
    assign full   = (wr_ptr[AW] != rd_ptr[AW]) & (wr_ptr[AW-1:0] == rd_ptr[AW-1:0]);
    assign accept = push & ~full;
    assign drop   = push & full;
    assign head   = mem[rd_ptr[AW-1:0]];

    always @(posedge clk) begin
        if (accept) mem[wr_ptr[AW-1:0]] <= din;
    end

    always @(posedge clk) begin
        if (rst) begin
            wr_ptr <= {(AW+1){1'b0}};
            rd_ptr <= {(AW+1){1'b0}};
        end else begin
            if (accept) wr_ptr <= wr_ptr + 1'b1;
            if (do_pop) rd_ptr <= rd_ptr + 1'b1;
        end
    end

endmodule
