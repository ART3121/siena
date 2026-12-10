`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_agu
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Address generator of the NPU, for the memory in full form.
//              While run, k walks the inputs of a sum and j the output
//              groups; pp points to the next weight word and vp to the bias
//              word of group j. rd = window + k is the activation to read.
//              At the end of a position (pos_end) a conv1D repeats the same
//              weights: pp goes back to pp_first, and vp to vp_first unless
//              the layer has a bias per position (keep_vp). run_end marks the
//              last product of the layer. clr_kj and clr_ptr come from
//              npu_fsm. Synchronous reset of the pointers.
// ======================================================================== //
module npu_agu #(
    parameter KB = 6,                   // bits of an activation index
    parameter PB = 13,                  // bits of a weight address
    parameter VB = 8                    // bits of a bias address
)(
    input               clk,
    input               rst,
    input               run,
    input               clr_kj,
    input               clr_ptr,
    input      [KB-1:0] ni_m1,          // inputs of a sum minus 1
    input      [KB-1:0] ng_m1,          // output groups minus 1
    input               last_pos,
    input               keep_vp,
    input      [PB-1:0] pp_first,
    input      [VB-1:0] vp_first,
    input      [KB-1:0] window,
    output reg [KB-1:0] k,
    output reg [PB-1:0] pp,
    output reg [VB-1:0] vp,
    output     [KB-1:0] rd,
    output              last_k,
    output              pos_end,
    output              run_end
);

    reg [KB-1:0] j;

// Auxiliar Wires
    wire last_j    = (j == ng_m1);
    wire rewind    = pos_end & ~last_pos;   // another position: the same weights again
    wire rewind_vp = rewind & ~keep_vp;

    assign last_k  = (k == ni_m1);
    assign pos_end = run & last_k & last_j;
    assign run_end = pos_end & last_pos;
    assign rd      = window + k;

// Pointers
    always @(posedge clk) begin
        if (rst | clr_ptr) begin
            pp <= {PB{1'b0}};
            vp <= {VB{1'b0}};
        end else if (run) begin
            pp <= rewind ? pp_first : pp + 1'b1;
            if (last_k) vp <= rewind_vp ? vp_first : vp + 1'b1;
        end
    end

// Counters
    always @(posedge clk) begin
        if (!rst) begin
            if (clr_kj) begin
                k <= {KB{1'b0}};
                j <= {KB{1'b0}};
            end else if (run) begin
                k <= last_k ? {KB{1'b0}} : k + 1'b1;
                if (last_k) j <= last_j ? {KB{1'b0}} : j + 1'b1;
            end
        end
    end

endmodule
