`timescale 1ns / 1ps

// Escrito por modelo/gera_sapho_npu.py: não editar.
// O processador SAPHO jet_tagger_link_semlaco com a NPU da rede jet_tagger (64 MACs) no link 0.
// Por fora, as portas de um processador: in, out, req_in e out_en.
`include "gerado/jet_tagger_serie_m64/rede.v"

module sapho_jet_tagger_link_semlaco_m64 (
	input  clk, rst,
	input  signed [12:0] in,
	output signed [12:0] out,
	output req_in, out_en
);

wire toma, valeu, cade, taqui;
wire [12:0] toma_dado, cade_dado;
wire x_valido, x_pronto, y_valido, fim;
wire [12:0] x_dado;
wire [831:0] y_dado;

jet_tagger_link_semlaco sapho (
	.clk(clk), .rst(rst), .in(in), .out(out), .req_in(req_in), .out_en(out_en),
	.toma_0(toma), .valeu_0(valeu), .toma_dado(toma_dado),
	.cade_0(cade), .taqui_0(taqui), .cade_dado_0(cade_dado)
);

link_sapho #(.NB(13), .XB(13), .NM(64), .NS(5)) elo (
	.clk(clk), .rst(rst),
	.toma(toma), .valeu(valeu), .toma_dado(toma_dado),
	.cade(cade), .taqui(taqui), .cade_dado(cade_dado),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado)
);

rede_jet_tagger rede (
	.clk(clk), .rst(rst),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

endmodule
