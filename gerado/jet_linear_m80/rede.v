`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_linear, 16 -> 5.
// Botão: 80 multiplicadores pedidos, 80 usados, 5x16 por camada.
// Latência: 4 ciclos da entrada aceita à saída válida.
module rede_jet_linear (
	input  clk, rst,
	input  [127:0] x,          // 16 entradas de 8 bits
	input  valido_e,
	output pronto_e,
	output [49:0] y,          // 5 saídas de 10 bits
	output valido_s,
	input  pronto_s
);


// densa1: 16 -> 5, 5 MACs de 16 produtos por ciclo, 4 ciclos
densa #(
	.NE(16), .NS(5), .NM(5), .NP(16),
	.XB(8), .WB(14), .AB(27), .YB(10),
	.DESLOCA(10), .RELU(0),
	.PESOS("gerado/jet_linear_m80/camada1_pesos.hex"), .VIES("gerado/jet_linear_m80/camada1_vies.hex")
) camada1 (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

endmodule
