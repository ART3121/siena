`timescale 1ns / 1ps

// Confere rtl/core/mac.v contra o modelo de referência: NS somas de N termos,
// uma atrás da outra, sem ciclo entre elas. Os vetores vêm de
// tools/gera_vetores.py; N e NS são os ENTRADAS e SOMAS de lá.
module mac_tb;

parameter XB = 16, WB = 16, AB = 40;
parameter N  = 32;
parameter NS = 100;

reg clk = 0, clr = 0, en = 0;
reg  signed [XB-1:0] x = 0;
reg  signed [WB-1:0] w = 0;
wire signed [AB-1:0] acc;

mac #(.XB(XB), .WB(WB), .AB(AB)) dut (
	.clk(clk), .clr(clr), .en(en), .x(x), .w(w), .acc(acc)
);

reg [XB-1:0] vx   [0:N*NS-1];
reg [WB-1:0] vw   [0:N*NS-1];
reg [AB-1:0] vacc [0:NS-1];

integer s, k;
integer erros = 0;

always #5 clk = ~clk;

task confere(input [AB-1:0] esperado, input integer soma);
	if (acc !== esperado) begin
		erros = erros + 1;
		if (erros <= 10)
			$display("ERRO na soma %0d: acc = %h, esperado %h", soma, acc, esperado);
	end
endtask

initial begin
	$dumpfile("mac_tb.fst");
	$dumpvars(0, mac_tb);
	$readmemh("tb/vectors/mac_x.hex", vx);
	$readmemh("tb/vectors/mac_w.hex", vw);
	$readmemh("tb/vectors/mac_acc.hex", vacc);

	// as entradas mudam na borda de descida; o MAC as lê na de subida
	@(negedge clk);
	for (s = 0; s < NS; s = s + 1) begin
		for (k = 0; k < N; k = k + 1) begin
			en  = 1;
			clr = (k == 0);
			x   = vx[s*N + k];
			w   = vw[s*N + k];
			@(negedge clk);
		end
		confere(vacc[s], s);
	end

	// sem en, o acumulador fica como está
	en = 0; clr = 0;
	repeat (3) @(negedge clk);
	confere(vacc[NS-1], NS - 1);

	// clr sem en zera
	clr = 1;
	@(negedge clk);
	confere({AB{1'b0}}, NS);

	if (erros == 0) begin
		$display("mac_tb: PASSOU, %0d somas de %0d termos", NS, N);
		$finish;
	end else begin
		$display("mac_tb: FALHOU, %0d erros", erros);
		$fatal(1);
	end
end

endmodule
