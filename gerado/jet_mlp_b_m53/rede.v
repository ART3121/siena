`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_mlp_b, 16 -> 32 -> 16 -> 5.
// Botão: 53 multiplicadores pedidos, 52 usados, 11x2 + 2x11 + 1x8 por camada.
// Latência: 67 ciclos da entrada aceita à saída válida.
module rede_jet_mlp_b (
	input  clk, rst,
	input  [127:0] x,          // 16 entradas de 8 bits
	input  valido_e,
	output pronto_e,
	output [49:0] y,          // 5 saídas de 10 bits
	output valido_s,
	input  pronto_s
);

wire [287:0] a1;
wire v1, p1;
wire [175:0] a2;
wire v2, p2;

// densa1: 16 -> 32, 11 MACs de 2 produtos por ciclo, 27 ciclos
densa #(
	.NE(16), .NS(32), .NM(11), .NP(2),
	.XB(8), .WB(13), .AB(26), .YB(9),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_mlp_b_m53/camada1_pesos.hex"), .VIES("gerado/jet_mlp_b_m53/camada1_vies.hex")
) camada1 (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(a1), .valido_s(v1), .pronto_s(p1)
);

// densa2: 32 -> 16, 2 MACs de 11 produtos por ciclo, 27 ciclos
densa #(
	.NE(32), .NS(16), .NM(2), .NP(11),
	.XB(9), .WB(13), .AB(28), .YB(11),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_mlp_b_m53/camada2_pesos.hex"), .VIES("gerado/jet_mlp_b_m53/camada2_vies.hex")
) camada2 (
	.clk(clk), .rst(rst),
	.x(a1), .valido_e(v1), .pronto_e(p1),
	.y(a2), .valido_s(v2), .pronto_s(p2)
);

// densa3: 16 -> 5, 1 MACs de 8 produtos por ciclo, 13 ciclos
densa #(
	.NE(16), .NS(5), .NM(1), .NP(8),
	.XB(11), .WB(12), .AB(28), .YB(10),
	.DESLOCA(10), .RELU(0),
	.PESOS("gerado/jet_mlp_b_m53/camada3_pesos.hex"), .VIES("gerado/jet_mlp_b_m53/camada3_vies.hex")
) camada3 (
	.clk(clk), .rst(rst),
	.x(a2), .valido_e(v2), .pronto_e(p2),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

endmodule
