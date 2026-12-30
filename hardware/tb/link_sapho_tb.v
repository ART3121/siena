`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: link_sapho_tb
// Author:      Arthur Araújo Martins
// Date:        2026-12-05
//
// Description: Checks modules/sapho/link_sapho.v alone, with no processor
//              and no network: both sides are models that follow the protocol
//              and get in the way on purpose.
//                writer   plays the processor's toma: flips toma with the
//                         word on toma_dado, waits for valeu to match and
//                         then corrupts toma_dado. It offers the first word
//                         of the next vector without waiting for the previous
//                         one's outputs.
//                network  drops x_ready at random, checks every input (the
//                         word's XB low bits, in order) and checks that the
//                         first input of a vector only arrives after all the
//                         previous vector's outputs were taken. After the
//                         last input it waits a random time and releases the
//                         output groups, back to back or spaced, with garbage
//                         in the unused positions of the last group.
//                reader   plays cade: waits for taqui to differ from cade,
//                         checks cade_dado (the output, sign-extended, in
//                         order) and flips cade, sometimes late.
//              Each bench is a combination of word, activation, MACs and
//              outputs, and among them are those of the systems
//              siena generates with host = "sapho".
// ======================================================================== //
module link_sapho_bench #(
    parameter NB   = 16,
    parameter XB   = 10,
    parameter NM   = 4,
    parameter NO   = 10,
    parameter NI   = 6,
    parameter NV   = 200,
    parameter SEED = 1
)(
    input             clk,
    input             rst,
    output reg        done,
    output reg [31:0] errors
);

    localparam NG = (NO + NM - 1) / NM;
    localparam RECV = 0, THINK = 1, RELEASE = 2;

    // word k of vector n, and output j: scattered bits, with and without the sign bit
    function [31:0] mix(input integer a, input integer b);
        reg [31:0] m;
        begin
            m   = a * 32'd1103515245 + b * 32'd40503 + SEED * 32'd2654435761 + 32'd12345;
            m   = m ^ (m >> 15);
            m   = m * 32'd2246822519;
            mix = m ^ (m >> 13);
        end
    endfunction

    function [31:0] rnd(input integer mask);
        rnd = $random & mask;
    endfunction

    reg              toma;
    reg              cade;
    reg              x_ready;
    reg              y_valid;
    reg     [NB-1:0] toma_dado;
    reg  [NM*XB-1:0] y_data;
    wire             valeu;
    wire             taqui;
    wire             x_valid;
    wire    [NB-1:0] cade_dado;
    wire    [XB-1:0] x_data;

// Instances
    link_sapho #(
        .NB(NB),
        .XB(XB),
        .NM(NM),
        .NO(NO)
    ) dut (
        .clk(clk),
        .rst(rst),
        .toma(toma),
        .valeu(valeu),
        .toma_dado(toma_dado),
        .cade(cade),
        .taqui(taqui),
        .cade_dado(cade_dado),
        .x_valid(x_valid),
        .x_data(x_data),
        .x_ready(x_ready),
        .y_valid(y_valid),
        .y_data(y_data)
    );

// Writer
    integer wn, wk, wait_w;
    reg     waiting;

    always @(posedge clk) begin
        if (rst) begin
            toma <= 0; toma_dado <= 0; waiting <= 0; wn = 0; wk = 0; wait_w = 0;
        end else if (!waiting) begin
            if (wn < NV) begin
                if (wait_w == 0) begin
                    toma      <= ~toma;
                    toma_dado <= mix(wn, wk);
                    waiting   <= 1;
                end else
                    wait_w = wait_w - 1;
            end
        end else if (valeu == toma) begin
            waiting   <= 0;
            toma_dado <= ~toma_dado;
            wait_w = rnd(3);
            wk = wk + 1;
            if (wk == NI) begin wk = 0; wn = wn + 1; end
        end
    end

// Network
    integer state, rn, rk, pause, g, m, taken_total;
    reg [31:0] v;

    always @(posedge clk) begin
        y_valid <= 0;
        if (rst) begin
            state = RECV; rn = 0; rk = 0; pause = 0; g = 0; x_ready <= 0;
        end else begin
            x_ready <= (state == RECV) && rnd(3) != 0;
            case (state)
                RECV: if (x_valid && x_ready) begin
                    v = mix(rn, rk);
                    if (x_data !== v[XB-1:0]) begin
                        errors = errors + 1;
                        if (errors <= 10) $display("ERROR (bench %0d): input %0d of vector %0d: %h, expected %h", SEED, rk, rn, x_data, v[XB-1:0]);
                    end
                    if (rk == 0 && taken_total != rn * NO) begin
                        errors = errors + 1;
                        if (errors <= 10) $display("ERROR (bench %0d): vector %0d entered with %0d outputs taken, of %0d", SEED, rn, taken_total, rn * NO);
                    end
                    rk = rk + 1;
                    if (rk == NI) begin
                        rk = 0; state = THINK; pause = rnd(7); x_ready <= 0;
                    end
                end
                THINK: if (pause == 0) begin state = RELEASE; g = 0; end else pause = pause - 1;
                RELEASE: if (pause != 0) pause = pause - 1;
                else if (g == NG) begin
                    state = RECV; rn = rn + 1;
                end else begin
                    for (m = 0; m < NM; m = m + 1) begin
                        v = (g * NM + m < NO) ? mix(rn + 1000, g * NM + m) : $random;
                        y_data[m*XB +: XB] <= v[XB-1:0];
                    end
                    y_valid <= 1;
                    g = g + 1;
                    pause = (rnd(3) == 0) ? rnd(7) : 0;     // almost always back to back
                end
            endcase
        end
    end

// Reader
    integer ln, lj, wait_r;
    reg [31:0] w;

    always @(posedge clk) begin
        if (rst) begin
            cade <= 0; done <= 0; errors = 0; ln = 0; lj = 0; wait_r = 0; taken_total = 0;
        end else if (taqui != cade) begin
            if (wait_r != 0)
                wait_r = wait_r - 1;
            else begin
                w = mix(ln + 1000, lj);
                if (cade_dado !== {{(NB-XB){w[XB-1]}}, w[XB-1:0]}) begin
                    errors = errors + 1;
                    if (errors <= 10) $display("ERROR (bench %0d): output %0d of vector %0d: %h, expected %h", SEED, lj, ln, cade_dado, {{(NB-XB){w[XB-1]}}, w[XB-1:0]});
                end
                cade <= ~cade;
                taken_total = taken_total + 1;
                wait_r = (rnd(3) == 0) ? rnd(31) : 0;
                lj = lj + 1;
                if (lj == NO) begin
                    lj = 0; ln = ln + 1;
                    if (ln == NV) done <= 1;
                end
            end
        end
    end

endmodule


module link_sapho_tb;

    localparam NBENCH = 7, LIMIT = 200000;

    reg                clk = 0;
    reg                rst = 1;
    wire  [NBENCH-1:0] done;
    wire        [31:0] errors [0:NBENCH-1];

    always #5 clk = ~clk;

// Instances
    // those of the systems: jet tagger with 1, 16 and 64 MACs, and the CNN with 1 and 16
    link_sapho_bench #(.NB(13), .XB(13), .NM(1),  .NO(5),  .NI(16), .SEED(1)) b0 (clk, rst, done[0], errors[0]);
    link_sapho_bench #(.NB(13), .XB(13), .NM(16), .NO(5),  .NI(16), .SEED(2)) b1 (clk, rst, done[1], errors[1]);
    link_sapho_bench #(.NB(32), .XB(13), .NM(64), .NO(5),  .NI(16), .SEED(3)) b2 (clk, rst, done[2], errors[2]);
    link_sapho_bench #(.NB(18), .XB(18), .NM(1),  .NO(1),  .NI(7),  .SEED(4)) b3 (clk, rst, done[3], errors[3]);
    link_sapho_bench #(.NB(32), .XB(18), .NM(16), .NO(1),  .NI(7),  .SEED(5)) b4 (clk, rst, done[4], errors[4]);
    // several groups, the last one half full
    link_sapho_bench #(.NB(16), .XB(10), .NM(4),  .NO(10), .NI(6),  .SEED(6)) b5 (clk, rst, done[5], errors[5]);
    link_sapho_bench #(.NB(20), .XB(9),  .NM(2),  .NO(7),  .NI(3),  .SEED(7)) b6 (clk, rst, done[6], errors[6]);

    integer cycle = 0, i, total;

    initial begin
        repeat (3) @(negedge clk);
        rst = 0;
    end

    always @(posedge clk) begin
        cycle = cycle + 1;
        if (&done || cycle > LIMIT) begin
            total = 0;
            for (i = 0; i < NBENCH; i = i + 1) total = total + errors[i];
            if (&done && total == 0) begin
                $display("link_sapho_tb: PASSED, %0d benches of 200 vectors, %0d cycles", NBENCH, cycle);
                $finish;
            end else begin
                $display("link_sapho_tb: FAILED, %0d errors, benches that finished: %b, %0d cycles", total, done, cycle);
                $fatal(1);
            end
        end
    end

endmodule
