`timescale 1ns / 1ps

// Confere rtl/core/densa.v contra o modelo de referência: NV entradas, cada uma
// com as NS saídas esperadas. Os vetores e os parâmetros da camada
// (densa_param.vh) vêm de tools/gera_vetores.py.
module densa_tb;

`include "tb/vectors/densa_param.vh"

reg clk = 0, rst = 1;
reg  [NE*XB-1:0] x = 0;
reg              valido_e = 0, pronto_s = 0;
wire             pronto_e, valido_s;
wire [NS*YB-1:0] y;

densa #(
	.NE(NE), .NS(NS), .NM(NM), .NP(NP), .XB(XB), .WB(WB), .AB(AB), .YB(YB),
	.DESLOCA(DESLOCA), .RELU(RELU),
	.PESOS("tb/vectors/densa_pesos.hex"), .VIES("tb/vectors/densa_vies.hex")
) dut (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

reg [XB-1:0] vx [0:NV*NE-1];
reg [YB-1:0] vy [0:NV*NS-1];

integer n, k, j;
integer erros = 0, ciclos = 0, ciclos_medidos = 0;

always #5 clk = ~clk;
always @ (posedge clk) ciclos = ciclos + 1;

initial begin
	$dumpfile("densa_tb.fst");
	$dumpvars(0, densa_tb);
	$readmemh("tb/vectors/densa_x.hex", vx);
	$readmemh("tb/vectors/densa_y.hex", vy);

	repeat (3) @(negedge clk);
	rst = 0;

	for (n = 0; n < NV; n = n + 1) begin
		// entrega a entrada n e espera a camada aceitar
		for (k = 0; k < NE; k = k + 1) x[k*XB +: XB] = vx[n*NE + k];
		valido_e = 1;
		while (!pronto_e) @(negedge clk);
		@(negedge clk);          // a borda de subida antes desta descida aceitou a entrada
		valido_e = 0;
		x = {NE*XB{1'bx}};       // a camada tem que ter guardado a entrada
		ciclos = 1;

		while (!valido_s) @(negedge clk);
		ciclos_medidos = ciclos;
		for (j = 0; j < NS; j = j + 1)
			if (y[j*YB +: YB] !== vy[n*NS + j]) begin
				erros = erros + 1;
				if (erros <= 10)
					$display("ERRO na entrada %0d, saída %0d: %h, esperado %h",
					         n, j, y[j*YB +: YB], vy[n*NS + j]);
			end

		// a saída fica até ser aceita; nas entradas ímpares, demora dois ciclos
		if (n % 2) repeat (2) @(negedge clk);
		pronto_s = 1;
		@(negedge clk);
		pronto_s = 0;
	end

	if (erros == 0) begin
		$display("densa_tb: PASSOU, %0d entradas de %0d -> %0d com %0d MACs de %0d produtos por ciclo, %0d ciclos por entrada",
		         NV, NE, NS, NM, NP, ciclos_medidos);
		$finish;
	end else begin
		$display("densa_tb: FALHOU, %0d erros", erros);
		$fatal(1);
	end
end

endmodule
