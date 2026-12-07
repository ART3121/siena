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
//                                         T, valeu is the adapter's C, and
//                                         the word stays on toma_dado while
//                                         it waits
//                cade, taqui, cade_dado   the processor reads: taqui is the
//                                         adapter's T, cade is its C, and the
//                                         word stays on cade_dado until it
//                                         is taken
//              The names are the processor's pins; for link 0, toma_0,
//              valeu_0, cade_0, taqui_0, cade_dado_0 and toma_dado.
//
//              On the network side, the interface of rtl/core/npu.v: x_valid,
//              x_data and x_ready at the input; y_valid and y_data at the
//              output (the network's done is not used here).
//
//              Input: the word the processor offers goes straight to the
//              network (its XB low bits), and the adapter only acknowledges
//              (valeu) once the network has accepted it. There is no register
//              on the path: x_data is the processor's output bus.
//
//              Output: the network delivers its outputs in groups of NM, one
//              per y_valid cycle, and waits for nobody. The adapter stores
//              the groups and offers the NO outputs one at a time, in order,
//              sign-extended to NB bits. While any output is stored the
//              network takes no input: the program takes all NO outputs of a
//              window before sending the next one. Sending earlier locks both
//              sides with no warning; that is the program's responsibility,
//              as in the link.
//
//              Same clock as the processor. The program may use the _sync
//              forms (toma_sync, cade_sync), which skip the synchronizers on
//              its side; the plain forms also work, with more cycles per
//              word. The idea of two clocks, one for the processor and one
//              for the network, is in docs/notes/dois_relogios.md.
// ======================================================================== //
module link_sapho #(
    parameter NB = 32,                  // processor word (#NUBITS), at least XB
    parameter XB = 14,                  // bits of one network activation
    parameter NM = 1,                   // outputs per group (the network's MACs, a power of 2)
    parameter NO = 5                    // network outputs
)(
    input                    clk,
    input                    rst,
    input                    toma,
    output reg               valeu,
    input           [NB-1:0] toma_dado,
    input                    cade,
    output reg               taqui,
    output          [NB-1:0] cade_dado,
    output                   x_valid,
    output          [XB-1:0] x_data,
    input                    x_ready,
    input                    y_valid,
    input        [NM*XB-1:0] y_data
);

    localparam MB = $clog2(NM);                 // bits of the position within a group
    localparam NG = (NO + NM - 1) / NM;         // output groups
    localparam LG = (NO < NM) ? NO : NM;        // outputs stored from each group
    localparam SW = (NO > 1) ? $clog2(NO) : 1;  // bits of an output index
    localparam GW = $clog2(NG + 1);             // bits of the number of stored groups

// Auxiliar Registers
    reg    [GW-1:0] stored;                     // groups stored
    reg    [SW-1:0] idx;                        // the output whose turn it is
    reg             offered;                    // that output is on cade_dado, waiting for the processor
    reg [LG*XB-1:0] grp;                        // that output's group

// Auxiliar Wires
    wire [SW-1:0] grp_idx = idx >> MB;                      // the group of the current output
    wire [SW-1:0] pos     = idx & ((1 << MB) - 1);          // and its position in the group
    wire [XB-1:0] word    = grp[pos*XB +: XB];

// Processor to network
    assign x_valid = (toma != valeu) & (stored == 0);
    assign x_data  = toma_dado[XB-1:0];

    always @(posedge clk) begin
        if      (rst)               valeu <= 1'b0;
        else if (x_valid & x_ready) valeu <= toma;
    end

// Network to processor
    assign cade_dado = {{(NB-XB){word[XB-1]}}, word};

    generate
        if (NG == 1) begin : g_one_group
            always @(posedge clk) if (y_valid) grp <= y_data[LG*XB-1:0];
        end else begin : g_groups
            reg [LG*XB-1:0] store [0:NG-1];
            always @(posedge clk) begin
                if (y_valid) store[stored] <= y_data[LG*XB-1:0];
                grp <= store[grp_idx];
            end
        end
    endgenerate

    // The offer and grp change on the same edge: in the first cycle the
    // processor can see taqui flipped, grp already holds the current group.
    wire taken = offered & (taqui == cade);     // the processor took the current output

    always @(posedge clk) begin
        if (rst) begin
            taqui   <= 1'b0;
            stored  <= {GW{1'b0}};
            idx     <= {SW{1'b0}};
            offered <= 1'b0;
        end else begin
            if (y_valid) stored <= stored + 1'b1;
            if (!offered) begin
                if (grp_idx < stored) begin             // the current output's group is already stored
                    taqui   <= ~taqui;
                    offered <= 1'b1;
                end
            end else if (taken) begin
                offered <= 1'b0;
                if (idx == NO - 1) begin                // it was the last one: the network takes inputs again
                    idx    <= {SW{1'b0}};
                    stored <= {GW{1'b0}};
                end else
                    idx <= idx + 1'b1;
            end
        end
    end

endmodule
