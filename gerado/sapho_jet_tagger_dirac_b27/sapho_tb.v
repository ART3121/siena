`timescale 1ns / 1ps

// Escrito por modelo/gera_sapho.py a partir de tb/sapho_tb.v.modelo: não editar.
//
// Confere o processador SAPHO jet_tagger_dirac_b27, que roda a rede jet_tagger em C±, contra o
// modelo de referência, e conta os ciclos de cada jato. O processador pede
// cada entrada em req (in(0) no programa) e entrega cada saída com en
// (out(0, ...)). O tempo de um jato vai do ciclo em que ele pede a primeira
// entrada ao ciclo em que entrega a última saída; ele depende dos dados,
// porque a saturação é um desvio no programa, então saem o menor e o maior.
// Dos NV vetores, os NJ primeiros são jatos de teste e os outros são vetores
// de canto, feitos para saturar: são conferidos como os jatos, e o tempo
// deles sai à parte.

module sapho_tb;

localparam NV = 104, NJ = 100, NE = 16, NS = 5, NB = 27, LIMITE = 18744960;

reg clk = 0, rst = 1;
wire signed [NB-1:0] saida;
wire req, en;

reg [NB-1:0] vx [0:NV*NE-1];
reg [NB-1:0] vy [0:NV*NS-1];

integer ix = 0, iy = 0;
wire signed [NB-1:0] entrada = ix < NV*NE ? vx[ix] : {NB{1'b0}};

jet_tagger_dirac_b27 dut (clk, rst, entrada, saida, req, en);

integer erros = 0, ciclo = 0, inicio = 0;
integer lat, lat_min = 0, lat_max = 0, per, per_min = 0, per_max = 0, canto_min = 0, canto_max = 0;

always #5 clk = ~clk;

initial begin
	$readmemh("gerado/sapho_jet_tagger_dirac_b27/x.hex", vx);
	$readmemh("gerado/sapho_jet_tagger_dirac_b27/y.hex", vy);
	repeat (3) @(negedge clk);
	rst = 0;
end

always @ (posedge clk) begin
	ciclo = ciclo + 1;
	if (ciclo > LIMITE) begin
		$display("sapho_tb: FALHOU, %0d saídas de %0d em %0d ciclos", iy, NV*NS, LIMITE);
		$fatal(1);
	end
	if (req) begin
		if (ix % NE == 0) begin
			if (ix != 0 && ix <= NJ*NE) begin
				per = ciclo - inicio;
				if (per_min == 0 || per < per_min) per_min = per;
				if (per > per_max) per_max = per;
			end
			inicio = ciclo;
		end
		ix <= ix + 1;
	end
	if (en) begin
		if (saida !== vy[iy]) begin
			erros = erros + 1;
			if (erros <= 10)
				$display("ERRO no jato %0d, saída %0d: %0d, esperado %0d",
				         iy / NS, iy % NS, saida, $signed(vy[iy]));
		end
		iy = iy + 1;
		if (iy % NS == 0) begin
			lat = ciclo - inicio + 1;
			if (iy <= NJ*NS) begin
				if (lat_min == 0 || lat < lat_min) lat_min = lat;
				if (lat > lat_max) lat_max = lat;
			end else begin
				if (canto_min == 0 || lat < canto_min) canto_min = lat;
				if (lat > canto_max) canto_max = lat;
			end
		end
		if (iy == NV*NS) begin
			if (erros == 0) begin
				$display("sapho_tb: PASSOU, %0d jatos, latência de %0d a %0d ciclos, um jato a cada %0d a %0d ciclos; %0d vetores de canto, latência de %0d a %0d ciclos",
				         NJ, lat_min, lat_max, per_min, per_max, NV - NJ, canto_min, canto_max);
				$finish;
			end else begin
				$display("sapho_tb: FALHOU, %0d erros", erros);
				$fatal(1);
			end
		end
	end
end

endmodule
