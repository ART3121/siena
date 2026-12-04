`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_mlp_b, 16 -> 32 -> 16 -> 5.
// Botão: 1104 multiplicadores pedidos, 1104 usados, 32x16 + 16x32 + 5x16 por camada.
// Latência: 12 ciclos da entrada aceita à saída válida.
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

// densa1: 16 -> 32, 32 MACs de 16 produtos por ciclo, 4 ciclos
densa #(
	.NE(16), .NS(32), .NM(32), .NP(16),
	.XB(8), .WB(13), .AB(26), .YB(9),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_mlp_b_m1104/camada1_pesos.hex"), .VIES("gerado/jet_mlp_b_m1104/camada1_vies.hex")
) camada1 (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(a1), .valido_s(v1), .pronto_s(p1)
);

// densa2: 32 -> 16, 16 MACs de 32 produtos por ciclo, 4 ciclos
densa #(
	.NE(32), .NS(16), .NM(16), .NP(32),
	.XB(9), .WB(13), .AB(28), .YB(11),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_mlp_b_m1104/camada2_pesos.hex"), .VIES("gerado/jet_mlp_b_m1104/camada2_vies.hex")
) camada2 (
	.clk(clk), .rst(rst),
	.x(a1), .valido_e(v1), .pronto_e(p1),
	.y(a2), .valido_s(v2), .pronto_s(p2)
);

// densa3: 16 -> 5, 5 MACs de 16 produtos por ciclo, 4 ciclos
densa #(
	.NE(16), .NS(5), .NM(5), .NP(16),
	.XB(11), .WB(12), .AB(28), .YB(10),
	.DESLOCA(10), .RELU(0),
	.PESOS("gerado/jet_mlp_b_m1104/camada3_pesos.hex"), .VIES("gerado/jet_mlp_b_m1104/camada3_vies.hex")
) camada3 (
	.clk(clk), .rst(rst),
	.x(a2), .valido_e(v2), .pronto_e(p2),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

endmodule
