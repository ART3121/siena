`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: link_rx
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Processor to network side of the SAPHO link. A word is
//              waiting while the processor's toma differs from valeu; it goes
//              straight to the network (the XB low bits of toma_dado, no
//              register on the path) while no output is stored (empty), and
//              valeu follows toma once the network accepts it.
//              Synchronous reset.
// ======================================================================== //
module link_rx #(
    parameter NB = 32,                  // processor word
    parameter XB = 14                   // network activation bits
)(
    input                clk,
    input                rst,
    input                toma,
    input       [NB-1:0] toma_dado,
    input                empty,
    input                x_ready,
    output reg           valeu,
    output               x_valid,
    output      [XB-1:0] x_data
);

    assign x_valid = (toma != valeu) & empty;
    assign x_data  = toma_dado[XB-1:0];

    always @(posedge clk) begin
        if      (rst)               valeu <= 1'b0;
        else if (x_valid & x_ready) valeu <= toma;
    end

endmodule
