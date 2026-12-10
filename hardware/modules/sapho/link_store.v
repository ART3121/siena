`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: link_store
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Buffer of the network's output groups on the SAPHO link. The
//              network delivers NM outputs per y_valid cycle and waits for
//              nobody; each group is written at position stored, which
//              counts the groups held. grp is the group rd_grp asked for, one
//              cycle later (with a single group it is the stored group
//              itself). clear empties the buffer and has priority over a new
//              group. Synchronous reset.
// ======================================================================== //
module link_store #(
    parameter XB = 14,                  // network activation bits
    parameter NM = 1,                   // outputs per group
    parameter NO = 5,                   // network outputs
    parameter LG = 1,                   // outputs kept from each group: min(NO, NM)
    parameter SW = 3,                   // bits of an output index
    parameter GW = 3                    // bits of the number of stored groups
)(
    input                    clk,
    input                    rst,
    input                    y_valid,
    input        [NM*XB-1:0] y_data,
    input                    clear,
    input           [SW-1:0] rd_grp,
    output reg      [GW-1:0] stored,
    output reg   [LG*XB-1:0] grp
);

    localparam NG = (NO + NM - 1) / NM;         // output groups

// Group count
    always @(posedge clk) begin
        if      (rst | clear) stored <= {GW{1'b0}};
        else if (y_valid)     stored <= stored + 1'b1;
    end

// Groups
    generate
        if (NG == 1) begin : g_one_group
            always @(posedge clk) if (y_valid) grp <= y_data[LG*XB-1:0];
        end else begin : g_groups
            reg [LG*XB-1:0] store [0:NG-1];
            always @(posedge clk) begin
                if (y_valid) store[stored] <= y_data[LG*XB-1:0];
                grp <= store[rd_grp];
            end
        end
    endgenerate

endmodule
