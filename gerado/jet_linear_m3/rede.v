`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_linear, 16 -> 5.
// Botão: 3 multiplicadores pedidos, 3 usados, 1x3 por camada.
// Latência: 33 ciclos da entrada aceita à saída válida.
module rede_jet_linear (
	input  clk, rst,
	input  [127:0] x,          // 16 entradas de 8 bits
	input  valido_e,
	output pronto_e,
	output [49:0] y,          // 5 saídas de 10 bits
	output valido_s,
	input  pronto_s
);


// densa1: 16 -> 5, 1 MACs de 3 produtos por ciclo, 33 ciclos
densa #(
	.NE(16), .NS(5), .NM(1), .NP(3),
	.XB(8), .WB(14), .AB(27), .YB(10),
	.DESLOCA(10), .RELU(0),
	.PESOS("gerado/jet_linear_m3/camada1_pesos.hex"), .VIES("gerado/jet_linear_m3/camada1_vies.hex")
) camada1 (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

endmodule
