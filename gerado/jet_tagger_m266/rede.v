`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_tagger, 16 -> 64 -> 32 -> 32 -> 5.
// Botão: 266 multiplicadores pedidos, 264 usados, 64 + 8x13 + 32x2 + 1x32 por camada.
// Latência: 69 ciclos da entrada aceita à saída válida.
module rede_jet_tagger (
	input  clk, rst,
	input  [127:0] x,          // 16 entradas de 8 bits
	input  valido_e,
	output pronto_e,
	output [54:0] y,          // 5 saídas de 11 bits
	output valido_s,
	input  pronto_s
);

wire [831:0] a1;
wire v1, p1;
wire [383:0] a2;
wire v2, p2;
wire [383:0] a3;
wire v3, p3;

// fc1_relu: 16 -> 64, 64 MACs de 1 produtos por ciclo, 19 ciclos
densa #(
	.NE(16), .NS(64), .NM(64), .NP(1),
	.XB(8), .WB(16), .AB(29), .YB(13),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_tagger_m266/camada1_pesos.hex"), .VIES("gerado/jet_tagger_m266/camada1_vies.hex")
) camada1 (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(a1), .valido_s(v1), .pronto_s(p1)
);

// fc2_relu: 64 -> 32, 8 MACs de 13 produtos por ciclo, 23 ciclos
densa #(
	.NE(64), .NS(32), .NM(8), .NP(13),
	.XB(13), .WB(12), .AB(32), .YB(12),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_tagger_m266/camada2_pesos.hex"), .VIES("gerado/jet_tagger_m266/camada2_vies.hex")
) camada2 (
	.clk(clk), .rst(rst),
	.x(a1), .valido_e(v1), .pronto_e(p1),
	.y(a2), .valido_s(v2), .pronto_s(p2)
);

// fc3_relu: 32 -> 32, 32 MACs de 2 produtos por ciclo, 19 ciclos
densa #(
	.NE(32), .NS(32), .NM(32), .NP(2),
	.XB(12), .WB(13), .AB(31), .YB(12),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_tagger_m266/camada3_pesos.hex"), .VIES("gerado/jet_tagger_m266/camada3_vies.hex")
) camada3 (
	.clk(clk), .rst(rst),
	.x(a2), .valido_e(v2), .pronto_e(p2),
	.y(a3), .valido_s(v3), .pronto_s(p3)
);

// output_softmax: 32 -> 5, 1 MACs de 32 produtos por ciclo, 8 ciclos
densa #(
	.NE(32), .NS(5), .NM(1), .NP(32),
	.XB(12), .WB(13), .AB(31), .YB(11),
	.DESLOCA(10), .RELU(0),
	.PESOS("gerado/jet_tagger_m266/camada4_pesos.hex"), .VIES("gerado/jet_tagger_m266/camada4_vies.hex")
) camada4 (
	.clk(clk), .rst(rst),
	.x(a3), .valido_e(v3), .pronto_e(p3),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

endmodule
