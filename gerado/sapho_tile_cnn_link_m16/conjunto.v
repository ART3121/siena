`timescale 1ns / 1ps

// Escrito por modelo/gera_sapho_npu.py: não editar.
// O processador SAPHO tile_cnn_link com a NPU da rede tile_cnn (16 MACs) no link 0.
// Por fora, as portas de um processador: in, out, req_in e out_en.
`include "gerado/tile_cnn_serie_m16/rede.v"

module sapho_tile_cnn_link_m16 (
	input  clk, rst,
	input  signed [17:0] in,
	output signed [17:0] out,
	output req_in, out_en
);

wire toma, valeu, cade, taqui;
wire [17:0] toma_dado, cade_dado;
wire x_valido, x_pronto, y_valido, fim;
wire [17:0] x_dado;
wire [287:0] y_dado;

tile_cnn_link sapho (
	.clk(clk), .rst(rst), .in(in), .out(out), .req_in(req_in), .out_en(out_en),
	.toma_0(toma), .valeu_0(valeu), .toma_dado(toma_dado),
	.cade_0(cade), .taqui_0(taqui), .cade_dado_0(cade_dado)
);

link_sapho #(.NB(18), .XB(18), .NM(16), .NS(1)) elo (
	.clk(clk), .rst(rst),
	.toma(toma), .valeu(valeu), .toma_dado(toma_dado),
	.cade(cade), .taqui(taqui), .cade_dado(cade_dado),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado)
);

rede_tile_cnn rede (
	.clk(clk), .rst(rst),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

endmodule
