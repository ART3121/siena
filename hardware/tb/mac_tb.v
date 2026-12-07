`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: mac_tb
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Checks modules/core/mac.v against the reference model: NS sums
//              of N terms, one after the other, with no cycle between them.
//              The vectors come from tools/gera_vetores.py; N and NS are its
//              ENTRADAS and SOMAS.
// ======================================================================== //
module mac_tb;

    parameter XB = 16;
    parameter WB = 16;
    parameter AB = 40;
    parameter N  = 32;
    parameter NS = 100;

    reg                  clk = 0;
    reg                  clr = 0;
    reg                  en  = 0;
    reg  signed [XB-1:0] x   = 0;
    reg  signed [WB-1:0] w   = 0;
    wire signed [AB-1:0] acc;

// Instances
    mac #(
        .XB(XB),
        .WB(WB),
        .AB(AB)
    ) dut (
        .clk(clk),
        .clr(clr),
        .en(en),
        .x(x),
        .w(w),
        .acc(acc)
    );

// Vectors
    reg [XB-1:0] vx   [0:N*NS-1];
    reg [WB-1:0] vw   [0:N*NS-1];
    reg [AB-1:0] vacc [0:NS-1];

    integer s, k;
    integer errors = 0;

    always #5 clk = ~clk;

    task check(input [AB-1:0] expected, input integer sum);
        if (acc !== expected) begin
            errors = errors + 1;
            if (errors <= 10)
                $display("ERROR in sum %0d: acc = %h, expected %h", sum, acc, expected);
        end
    endtask

    initial begin
        $dumpfile("mac_tb.fst");
        $dumpvars(0, mac_tb);
        $readmemh("tb/vectors/mac_x.hex", vx);
        $readmemh("tb/vectors/mac_w.hex", vw);
        $readmemh("tb/vectors/mac_acc.hex", vacc);

        // the inputs change on the falling edge; the MAC reads them on the rising one
        @(negedge clk);
        for (s = 0; s < NS; s = s + 1) begin
            for (k = 0; k < N; k = k + 1) begin
                en  = 1;
                clr = (k == 0);
                x   = vx[s*N + k];
                w   = vw[s*N + k];
                @(negedge clk);
            end
            check(vacc[s], s);
        end

        // without en the accumulator holds
        en  = 0;
        clr = 0;
        repeat (3) @(negedge clk);
        check(vacc[NS-1], NS - 1);

        // clr without en clears
        clr = 1;
        @(negedge clk);
        check({AB{1'b0}}, NS);

        if (errors == 0) begin
            $display("mac_tb: PASSED, %0d sums of %0d terms", NS, N);
            $finish;
        end else begin
            $display("mac_tb: FAILED, %0d errors", errors);
            $fatal(1);
        end
    end

endmodule
