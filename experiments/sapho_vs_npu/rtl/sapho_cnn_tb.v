`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: sapho_cnn_tb
// Description: The CNN port for SAPHO (cnn_sapho, from ClethieB-cmd/sapho_cnn)
//              fed with the windows of entradas.hex: 7 words per window, each
//              the sample times 2^20, as the program reads them (fin). The
//              input handshake is the one of the port's own testbench
//              (cnn_sapho_test.v): on the falling edge after req_in rises
//              the next word goes to the input bus.
//              Writes saidas.txt: per window, the raw output (pred times
//              2^20, as fout gives it) and the cycle of out_en, counted from
//              the end of the reset.
// ======================================================================== //
module sapho_cnn_tb;

parameter N = 1;                       // windows in entradas.hex

reg               clk = 0;
reg               rst = 1;
reg  signed [31:0] mem [0:7*N-1];
reg  signed [31:0] sbuf = 0;
wire signed [31:0] in_data;
wire signed [31:0] out;
wire               req_in;
wire               out_en;
integer            k = 0;
integer            n = 0;
integer            ciclo = 0;
integer            fo;

always #5 clk = ~clk;

initial begin
    $readmemh("entradas.hex", mem);
    fo = $fopen("saidas.txt", "w");
    #20 rst = 0;
end

assign in_data = req_in ? sbuf : 32'sd0;

cnn_sapho u_cnn (.clk(clk), .rst(rst), .in(in_data), .out(out), .req_in(req_in), .out_en(out_en));

always @(negedge clk) if (!rst && req_in) begin
    sbuf = (k < 7 * N) ? mem[k] : 32'sd0;
    k = k + 1;
end

always @(posedge clk) begin
    if (!rst) ciclo <= ciclo + 1;
    if (out_en) begin
        $fwrite(fo, "%0d %0d\n", out, ciclo);
        n = n + 1;
        if (n >= N) begin
            $fclose(fo);
            $finish;
        end
    end
end

endmodule
