`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu_tb
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: Checks rtl/core/npu.v against the reference model, with more
//              than one network on the same hardware: for each network it
//              loads commands, weights and biases through the load port,
//              runs the test samples and checks every output. Between one
//              network and the next there is only a rst pulse: the memories
//              are rewritten, the circuit is the same. To see only the
//              result, without dumping the waveform: vvp ... +nowave
//
//              It follows the script written by tools/compila_npu.py (the
//              format is documented there), which also picks the NPU
//              parameters (npu_param.vh).
// ======================================================================== //
module npu_tb;

`include "tb/vectors/npu_param.vh"

    reg                  clk      = 0;
    reg                  rst      = 1;
    reg                  cfg_we   = 0;
    reg           [ 1:0] cfg_sel  = 0;
    reg           [23:0] cfg_addr = 0;
    reg         [AB-1:0] cfg_data = 0;
    reg                  x_valid  = 0;
    reg  signed [XB-1:0] x_data   = 0;
    wire                 x_ready;
    wire                 y_valid;
    wire                 done;
    wire     [NM*XB-1:0] y_data;

// Instances
    npu #(
        .XB(XB),
        .WB(WB),
        .AB(AB),
        .AMAX(AMAX),
        .WMAX(WMAX),
        .BMAX(BMAX),
        .LMAX(LMAX),
        .SB(SB),
        .HAS_RELU(HAS_RELU),
        .HAS_CONV(HAS_CONV),
        .FIXED_SHIFT(FIXED_SHIFT),
        .NM(NM),
        .SPARSE(SPARSE),
        .HAS_PAD(HAS_PAD),
        .HAS_POS_BIAS(HAS_POS_BIAS)
    ) dut (
        .clk(clk),
        .rst(rst),
        .cfg_we(cfg_we),
        .cfg_sel(cfg_sel),
        .cfg_addr(cfg_addr),
        .cfg_data(cfg_data),
        .x_valid(x_valid),
        .x_data(x_data),
        .x_ready(x_ready),
        .y_valid(y_valid),
        .y_data(y_data),
        .done(done)
    );

// Script
    reg [71:0] script [0:NREG-1];
    reg  [3:0] op;
    reg [23:0] addr;
    reg [43:0] data;

    integer n;
    integer network = 0, samples = 0, words = 0;
    integer errors = 0, errors_network = 0;
    integer cycles = 0, cycles_sample = 0;
    reg     counting = 0;
    reg     open = 0;                       // the output group on y_data is still being checked

    always #5 clk = ~clk;
    always @(posedge clk) if (counting) cycles = cycles + 1;

    task summary;
        if (network > 0)
            $display("  network %0d: %0d words loaded, %0d samples, %0d cycles per sample, %0d errors",
                     network, words, samples, cycles_sample, errors_network);
    endtask

    initial begin
        if (!$test$plusargs("nowave")) begin
            $dumpfile("npu_tb.fst");
            $dumpvars(0, npu_tb);
        end
        $readmemh("tb/vectors/npu_script.hex", script);

        for (n = 0; n < NREG; n = n + 1) begin
            {op, addr, data} = script[n];
            case (op)
                4'd1, 4'd2, 4'd3: begin             // load: command, weight or bias
                    cfg_we   = 1;
                    cfg_sel  = op[1:0] - 2'd1;
                    cfg_addr = addr;
                    cfg_data = data[AB-1:0];
                    @(negedge clk);
                    cfg_we   = 0;
                    words    = words + 1;
                end
                4'd8: begin                         // load: the network's number of inputs
                    cfg_we   = 1;
                    cfg_sel  = 2'd3;
                    cfg_addr = 0;
                    cfg_data = data[AB-1:0];
                    @(negedge clk);
                    cfg_we   = 0;
                    words    = words + 1;
                end
                4'd4: begin                         // one input
                    if (!counting) begin
                        counting = 1;
                        cycles   = 0;
                    end
                    x_valid = 1;
                    x_data  = data[XB-1:0];
                    while (!x_ready) @(negedge clk);
                    @(negedge clk);
                    x_valid = 0;
                end
                4'd5: begin                         // one expected output; they leave in groups of NM
                    if (addr % NM == 0) begin
                        if (open) @(negedge clk);
                        while (!y_valid) @(negedge clk);
                    end
                    open = 1;
                    if (y_data[(addr % NM)*XB +: XB] !== data[XB-1:0]) begin
                        errors         = errors + 1;
                        errors_network = errors_network + 1;
                        if (errors <= 10)
                            $display("ERROR in network %0d, sample %0d, output %0d: %h, expected %h",
                                     network, samples, addr, y_data[(addr % NM)*XB +: XB], data[XB-1:0]);
                    end
                end
                4'd6: begin                         // end of the sample
                    open = 0;
                    while (!done) @(negedge clk);
                    @(negedge clk);
                    counting      = 0;
                    cycles_sample = cycles;
                    samples       = samples + 1;
                end
                4'd7: begin                         // next network (or, with address 1, the end)
                    summary;
                    network        = network + 1;
                    samples        = 0;
                    words          = 0;
                    errors_network = 0;
                    rst = 1;
                    repeat (3) @(negedge clk);
                    rst = 0;
                    repeat (2) @(negedge clk);
                end
                default: begin
                    $display("script record %0d has an unknown operation", n);
                    $fatal(1);
                end
            endcase
        end

        if (errors == 0) begin
            $display("npu_tb: PASSED, %0d networks on the same hardware", network - 1);
            $finish;
        end else begin
            $display("npu_tb: FAILED, %0d errors", errors);
            $fatal(1);
        end
    end

endmodule
