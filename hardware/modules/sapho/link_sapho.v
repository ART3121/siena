`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: link_sapho
// Author:      Arthur Araújo Martins
// Date:        2026-12-05
//
// Description: Adapter from the SAPHO link to a generated network: the
//              processor delivers the inputs with toma and takes the outputs
//              with cade, and the network is unchanged.
//
//              The link is the one in YANC 9.1 (docs/multiprocessor.md,
//              docs/design/toma-and-cade.md). In each direction each side
//              owns one level bit: the writer flips T when it offers a word,
//              the reader flips C when it takes it, and a word is waiting
//              while T differs from C. The adapter plays the partner:
//                toma, valeu, toma_dado   the processor writes: toma is its
//                                         T, valeu is the adapter's C
//                                         (link_rx)
//                cade, taqui, cade_dado   the processor reads: taqui is the
//                                         adapter's T, cade is its C
//                                         (link_tx)
//              The names are the processor's pins; for link 0, toma_0,
//              valeu_0, cade_0, taqui_0, cade_dado_0 and toma_dado.
//
//              On the network side, the interface of the generated NPU:
//              x_valid, x_data and x_ready at the input; y_valid and y_data
//              at the output (the network's done is not used here).
//
//              The network delivers its outputs in groups of NM and waits for
//              nobody; link_store keeps them and link_tx offers the NO
//              outputs one at a time. While any output is stored the network
//              takes no input: the program takes all NO outputs of a window
//              before sending the next one. Sending earlier locks both sides
//              with no warning; that is the program's responsibility, as in
//              the link.
//
//              Same clock as the processor. The program may use the _sync
//              forms (toma_sync, cade_sync), which skip the synchronizers on
//              its side; the plain forms also work, with more cycles per
//              word. The idea of two clocks is in docs/notes/dois_relogios.md.
// ======================================================================== //
module link_sapho #(
    parameter NB = 32,                  // processor word (#NUBITS), at least XB
    parameter XB = 14,                  // bits of one network activation
    parameter NM = 1,                   // outputs per group (the network's MACs, a power of 2)
    parameter NO = 5                    // network outputs
)(
    input              clk,
    input              rst,
    input              toma,
    output             valeu,
    input     [NB-1:0] toma_dado,
    input              cade,
    output             taqui,
    output    [NB-1:0] cade_dado,
    output             x_valid,
    output    [XB-1:0] x_data,
    input              x_ready,
    input              y_valid,
    input  [NM*XB-1:0] y_data
);

    localparam NG = (NO + NM - 1) / NM;         // output groups
    localparam LG = (NO < NM) ? NO : NM;        // outputs kept from each group
    localparam SW = (NO > 1) ? $clog2(NO) : 1;  // bits of an output index
    localparam GW = $clog2(NG + 1);             // bits of the number of stored groups

// Auxiliar Wires
    wire    [GW-1:0] stored;
    wire [LG*XB-1:0] grp;
    wire    [SW-1:0] rd_grp;
    wire             clear;

// Instances
    link_rx #(
        .NB(NB),
        .XB(XB)
    ) u_rx (
        .clk(clk),
        .rst(rst),
        .toma(toma),
        .toma_dado(toma_dado),
        .empty(stored == 0),
        .x_ready(x_ready),
        .valeu(valeu),
        .x_valid(x_valid),
        .x_data(x_data)
    );

    link_store #(
        .XB(XB),
        .NM(NM),
        .NO(NO),
        .LG(LG),
        .SW(SW),
        .GW(GW)
    ) u_store (
        .clk(clk),
        .rst(rst),
        .y_valid(y_valid),
        .y_data(y_data),
        .clear(clear),
        .rd_grp(rd_grp),
        .stored(stored),
        .grp(grp)
    );

    link_tx #(
        .NB(NB),
        .XB(XB),
        .NM(NM),
        .NO(NO),
        .LG(LG),
        .SW(SW),
        .GW(GW)
    ) u_tx (
        .clk(clk),
        .rst(rst),
        .cade(cade),
        .stored(stored),
        .grp(grp),
        .taqui(taqui),
        .cade_dado(cade_dado),
        .rd_grp(rd_grp),
        .clear(clear)
    );

endmodule
