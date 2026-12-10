`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: dense_tb
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Checks modules/dataflow/handshake/dense.v against the
//              reference model: NV inputs, each with its NO expected outputs.
//              The vectors and the layer parameters (dense_param.vh) come
//              from tools/gera_vetores.py.
// ======================================================================== //
module dense_tb;

`include "tb/vectors/dense_param.vh"

    reg              clk       = 0;
    reg              rst       = 1;
    reg  [NI*XB-1:0] x         = 0;
    reg              in_valid  = 0;
    reg              out_ready = 0;
    wire             in_ready;
    wire             out_valid;
    wire [NO*YB-1:0] y;

// Instances
    dense #(
        .NI(NI),
        .NO(NO),
        .NM(NM),
        .NP(NP),
        .XB(XB),
        .WB(WB),
        .AB(AB),
        .YB(YB),
        .SHIFT(SHIFT),
        .RELU(RELU),
        .WEIGHTS_FILE("tb/vectors/dense_weights.hex"),
        .BIAS_FILE("tb/vectors/dense_bias.hex")
    ) dut (
        .clk(clk),
        .rst(rst),
        .x(x),
        .in_valid(in_valid),
        .in_ready(in_ready),
        .y(y),
        .out_valid(out_valid),
        .out_ready(out_ready)
    );

// Vectors
    reg [XB-1:0] vx [0:NV*NI-1];
    reg [YB-1:0] vy [0:NV*NO-1];

    integer n, k, j;
    integer errors = 0, cycles = 0, cycles_measured = 0;

    always #5 clk = ~clk;
    always @(posedge clk) cycles = cycles + 1;

    initial begin
        $dumpfile("dense_tb.fst");
        $dumpvars(0, dense_tb);
        $readmemh("tb/vectors/dense_x.hex", vx);
        $readmemh("tb/vectors/dense_y.hex", vy);

        repeat (3) @(negedge clk);
        rst = 0;

        for (n = 0; n < NV; n = n + 1) begin
            // deliver input n and wait for the layer to accept it
            for (k = 0; k < NI; k = k + 1) x[k*XB +: XB] = vx[n*NI + k];
            in_valid = 1;
            while (!in_ready) @(negedge clk);
            @(negedge clk);             // the rising edge before this falling one accepted the input
            in_valid = 0;
            x = {NI*XB{1'bx}};          // the layer must have stored the input
            cycles = 1;

            while (!out_valid) @(negedge clk);
            cycles_measured = cycles;
            for (j = 0; j < NO; j = j + 1)
                if (y[j*YB +: YB] !== vy[n*NO + j]) begin
                    errors = errors + 1;
                    if (errors <= 10)
                        $display("ERROR in input %0d, output %0d: %h, expected %h",
                                 n, j, y[j*YB +: YB], vy[n*NO + j]);
                end

            // the output stays until accepted; on odd inputs it takes two cycles
            if (n % 2) repeat (2) @(negedge clk);
            out_ready = 1;
            @(negedge clk);
            out_ready = 0;
        end

        if (errors == 0) begin
            $display("dense_tb: PASSED, %0d inputs of %0d -> %0d with %0d MACs of %0d products per cycle, %0d cycles per input",
                     NV, NI, NO, NM, NP, cycles_measured);
            $finish;
        end else begin
            $display("dense_tb: FAILED, %0d errors", errors);
            $fatal(1);
        end
    end

endmodule
