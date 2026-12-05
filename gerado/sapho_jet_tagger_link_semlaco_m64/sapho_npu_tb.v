`timescale 1ns / 1ps

// Escrito por modelo/gera_sapho_npu.py a partir de tb/sapho_npu_tb.v.modelo: não editar.
//
// Confere o conjunto sapho_jet_tagger_link_semlaco_m64 contra o modelo de referência e conta os ciclos.
// O processador SAPHO jet_tagger_link_semlaco pede cada entrada em req (in(0) no programa),
// entrega à NPU da rede jet_tagger pelo link, pega as saídas de volta e entrega
// cada uma com en (out(0, ...)). O tempo de um vetor vai do ciclo em que o
// processador pede a primeira entrada ao ciclo em que entrega a última saída,
// e sai também em três trechos:
//   entrega    até a NPU receber a última entrada
//   rede       daí até o fim da NPU
//   devolução  daí até a última saída do processador
// Dos NV vetores, os NJ primeiros são os de teste da rede e os outros são
// vetores de canto, com as entradas nos extremos da faixa.
`include "gerado/sapho_jet_tagger_link_semlaco_m64/conjunto.v"

module sapho_npu_tb;

localparam NV = 102, NJ = 100, NE = 16, NS = 5, NB = 13, LIMITE = 334152;

reg clk = 0, rst = 1;
wire signed [NB-1:0] saida;
wire req, en;

reg [NB-1:0] vx [0:NV*NE-1];
reg [NB-1:0] vy [0:NV*NS-1];

integer ix = 0, iy = 0, nx = 0;
wire signed [NB-1:0] entrada = ix < NV*NE ? vx[ix] : {NB{1'b0}};

sapho_jet_tagger_link_semlaco_m64 dut (clk, rst, entrada, saida, req, en);

integer erros = 0, ciclo = 0, inicio = 0, entrou = 0, acabou = 0;
integer lat, lat_min = 0, lat_max = 0, per, per_min = 0, per_max = 0;
integer t_entrega = 0, t_rede = 0, t_devolve = 0;

always #5 clk = ~clk;

initial begin
	$readmemh("gerado/sapho_jet_tagger_link_semlaco_m64/x.hex", vx);
	$readmemh("gerado/sapho_jet_tagger_link_semlaco_m64/y.hex", vy);
	repeat (3) @(negedge clk);
	rst = 0;
end

always @ (posedge clk) begin
	ciclo = ciclo + 1;
	if (ciclo > LIMITE) begin
		$display("sapho_npu_tb: FALHOU, %0d saídas de %0d em %0d ciclos", iy, NV*NS, LIMITE);
		$fatal(1);
	end
	if (req) begin
		if (ix % NE == 0) begin
			if (ix != 0) begin
				per = ciclo - inicio;
				if (per_min == 0 || per < per_min) per_min = per;
				if (per > per_max) per_max = per;
			end
			inicio = ciclo;
		end
		ix <= ix + 1;
	end
	if (dut.x_valido && dut.x_pronto) begin
		nx = nx + 1;
		if (nx % NE == 0) entrou = ciclo;
	end
	if (dut.fim) acabou = ciclo;
	if (en) begin
		if (saida !== vy[iy]) begin
			erros = erros + 1;
			if (erros <= 10)
				$display("ERRO no vetor %0d, saída %0d: %0d, esperado %0d",
				         iy / NS, iy % NS, saida, $signed(vy[iy]));
		end
		iy = iy + 1;
		if (iy % NS == 0) begin
			lat = ciclo - inicio + 1;
			if (lat_min == 0 || lat < lat_min) lat_min = lat;
			if (lat > lat_max) begin
				lat_max   = lat;
				t_entrega = entrou - inicio + 1;
				t_rede    = acabou - entrou;
				t_devolve = ciclo - acabou;
			end
		end
		if (iy == NV*NS) begin
			if (erros == 0) begin
				$display("sapho_npu_tb: PASSOU, %0d vetores e %0d de canto, latência de %0d a %0d ciclos (entrega %0d, rede %0d, devolução %0d), um vetor a cada %0d a %0d ciclos",
				         NJ, NV - NJ, lat_min, lat_max, t_entrega, t_rede, t_devolve, per_min, per_max);
				$finish;
			end else begin
				$display("sapho_npu_tb: FALHOU, %0d erros", erros);
				$fatal(1);
			end
		end
	end
end

endmodule
