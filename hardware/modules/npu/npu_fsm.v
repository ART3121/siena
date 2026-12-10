`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_fsm
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Control of the NPU, one layer at a time.
//                LOAD   takes one input per cycle (recv) into the activation
//                       memory; after the network's last input it runs
//                RUN    the address generator walks the layer; run_end says
//                       the last product went in
//                DRAIN  waits 4 cycles for the pipeline and for the next
//                       command to leave the memory; then the next layer, or
//                       LOAD after the last one, with done for one cycle
//              It tells the address generator what to do with one-cycle
//              strobes: start (a layer is about to begin), clr_kj (clear the
//              input and group counters as RUN begins) and clr_ptr (rewind
//              the weight and bias pointers after the network). layer
//              addresses the command memory; half is the activation half the
//              layer reads. Synchronous reset.
// ======================================================================== //
module npu_fsm #(
    parameter KB = 6,                   // bits of an activation index
    parameter LB = 3                    // bits of a layer index
)(
    input               clk,
    input               rst,
    input               x_valid,
    input      [KB-1:0] inputs_m1,      // network inputs minus 1
    input               run_end,
    input               last_layer,
    output              x_ready,
    output              recv,
    output              run,
    output              load,
    output              start,
    output              clr_kj,
    output              clr_ptr,
    output reg [LB-1:0] layer,
    output reg          half,
    output reg [KB-1:0] cnt,            // inputs received so far
    output reg          done
);

    localparam LOAD = 2'd0, RUN = 2'd1, DRAIN = 2'd2;

    reg [1:0] state;
    reg [1:0] drn;                      // cycles in DRAIN

// Auxiliar Wires
    wire in_last   = recv & (cnt == inputs_m1);
    wire drain_mid = (state == DRAIN) & (drn == 2'd2);
    wire drain_end = (state == DRAIN) & (drn == 2'd3);

    assign load    = (state == LOAD);
    assign run     = (state == RUN);
    assign x_ready = load;
    assign recv    = x_valid & x_ready;
    assign start   = load | drain_end;
    assign clr_kj  = in_last | drain_end;
    assign clr_ptr = drain_mid & last_layer;

// State
    always @(posedge clk) begin
        done <= 1'b0;
        if (rst) begin
            state <= LOAD;
            layer <= {LB{1'b0}};
            half  <= 1'b0;
            cnt   <= {KB{1'b0}};
        end else case (state)
            LOAD: if (recv) begin
                cnt <= cnt + 1'b1;
                if (in_last) state <= RUN;
            end
            RUN: if (run_end) begin
                state <= DRAIN;
                drn   <= 2'd0;
            end
            DRAIN: begin
                drn <= drn + 1'b1;
                if (drain_mid) begin
                    done <= last_layer;
                    if (last_layer) begin
                        layer <= {LB{1'b0}};
                        half  <= 1'b0;
                        cnt   <= {KB{1'b0}};
                    end else begin
                        layer <= layer + 1'b1;
                        half  <= ~half;
                    end
                end
                if (drain_end) state <= last_layer ? LOAD : RUN;
            end
            default: state <= LOAD;
        endcase
    end

endmodule
