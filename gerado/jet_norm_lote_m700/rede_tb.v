`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py a partir de tb/rede_tb.v.modelo: não editar.
//
// Confere o circuito dedicado da rede jet_norm_lote contra o modelo de referência.
// Um processo entrega os jatos assim que o circuito aceita, outro confere as
// saídas, então as camadas trabalham ao mesmo tempo em jatos diferentes. Nas
// saídas ímpares o pronto demora dois ciclos, para exercitar a espera.
// Para não gravar a onda: vvp ... +semonda
`include "gerado/jet_norm_lote_m700/rede.v"

module rede_tb;

localparam NV = 30, NE = 16, XB = 10, NS = 5, YB = 11;

reg clk = 0, rst = 1;
reg  [NE*XB-1:0] x = 0;
reg              valido_e = 0, pronto_s = 0;
wire             pronto_e, valido_s;
wire [NS*YB-1:0] y;

rede_jet_norm_lote dut (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

reg [XB-1:0] vx [0:NV*NE-1];
reg [YB-1:0] vy [0:NV*NS-1];

integer n, k, m, j;
integer erros = 0, ciclos = 0, latencia = 0, primeira = 0, ultima = 0;

always #5 clk = ~clk;
always @ (posedge clk) ciclos = ciclos + 1;

// entrega
initial begin
	if (!$test$plusargs("semonda")) begin
		$dumpfile("rede_tb.fst");
		$dumpvars(0, rede_tb);
	end
	$readmemh("gerado/jet_norm_lote_m700/rede_x.hex", vx);
	$readmemh("gerado/jet_norm_lote_m700/rede_y.hex", vy);
	repeat (3) @(negedge clk);
	rst = 0;
	for (n = 0; n < NV; n = n + 1) begin
		for (k = 0; k < NE; k = k + 1) x[k*XB +: XB] = vx[n*NE + k];
		valido_e = 1;
		while (!pronto_e) @(negedge clk);
		@(negedge clk);          // a borda de subida antes desta descida aceitou a entrada
		if (n == 0) ciclos = 1;
		valido_e = 0;
		x = {NE*XB{1'bx}};       // o circuito tem que ter guardado a entrada
	end
end

// conferência
initial begin
	@(negedge rst);
	for (m = 0; m < NV; m = m + 1) begin
		while (!valido_s) @(negedge clk);
		if (m == 0) latencia = ciclos;
		if (m == 0) primeira = ciclos;
		ultima = ciclos;
		for (j = 0; j < NS; j = j + 1)
			if (y[j*YB +: YB] !== vy[m*NS + j]) begin
				erros = erros + 1;
				if (erros <= 10)
					$display("ERRO no jato %0d, saída %0d: %h, esperado %h", m, j, y[j*YB +: YB], vy[m*NS + j]);
			end
		if (m % 2) repeat (2) @(negedge clk);
		pronto_s = 1;
		@(negedge clk);
		pronto_s = 0;
	end
	if (erros == 0) begin
		$display("rede_tb: PASSOU, %0d jatos, latência de %0d ciclos, um jato a cada %0d ciclos",
		         NV, latencia, NV > 1 ? (ultima - primeira) / (NV - 1) : 0);
		$finish;
	end else begin
		$display("rede_tb: FALHOU, %0d erros", erros);
		$fatal(1);
	end
end

endmodule
