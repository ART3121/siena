`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_larga, 16 -> 100 -> 100 -> 100 -> 100 -> 100 -> 5.
// Botão: 2000 multiplicadores pedidos, 2000 usados, 100x2 + 100x5 + 100x4 + 100x4 + 100x4 + 5x20 por camada.
// Latência: 126 ciclos da entrada aceita à saída válida.
module rede_jet_larga (
	input  clk, rst,
	input  [127:0] x,          // 16 entradas de 8 bits
	input  valido_e,
	output pronto_e,
	output [44:0] y,          // 5 saídas de 9 bits
	output valido_s,
	input  pronto_s
);

wire [999:0] a1;
wire v1, p1;
wire [999:0] a2;
wire v2, p2;
wire [999:0] a3;
wire v3, p3;
wire [999:0] a4;
wire v4, p4;
wire [999:0] a5;
wire v5, p5;

// densa1: 16 -> 100, 100 MACs de 2 produtos por ciclo, 11 ciclos
densa #(
	.NE(16), .NS(100), .NM(100), .NP(2),
	.XB(8), .WB(12), .AB(25), .YB(10),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_larga_m2000/camada1_pesos.hex"), .VIES("gerado/jet_larga_m2000/camada1_vies.hex")
) camada1 (
	.clk(clk), .rst(rst),
	.x(x), .valido_e(valido_e), .pronto_e(pronto_e),
	.y(a1), .valido_s(v1), .pronto_s(p1)
);

// densa2: 100 -> 100, 100 MACs de 5 produtos por ciclo, 23 ciclos
densa #(
	.NE(100), .NS(100), .NM(100), .NP(5),
	.XB(10), .WB(11), .AB(29), .YB(10),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_larga_m2000/camada2_pesos.hex"), .VIES("gerado/jet_larga_m2000/camada2_vies.hex")
) camada2 (
	.clk(clk), .rst(rst),
	.x(a1), .valido_e(v1), .pronto_e(p1),
	.y(a2), .valido_s(v2), .pronto_s(p2)
);

// densa3: 100 -> 100, 100 MACs de 4 produtos por ciclo, 28 ciclos
densa #(
	.NE(100), .NS(100), .NM(100), .NP(4),
	.XB(10), .WB(11), .AB(29), .YB(10),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_larga_m2000/camada3_pesos.hex"), .VIES("gerado/jet_larga_m2000/camada3_vies.hex")
) camada3 (
	.clk(clk), .rst(rst),
	.x(a2), .valido_e(v2), .pronto_e(p2),
	.y(a3), .valido_s(v3), .pronto_s(p3)
);

// densa4: 100 -> 100, 100 MACs de 4 produtos por ciclo, 28 ciclos
densa #(
	.NE(100), .NS(100), .NM(100), .NP(4),
	.XB(10), .WB(11), .AB(29), .YB(10),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_larga_m2000/camada4_pesos.hex"), .VIES("gerado/jet_larga_m2000/camada4_vies.hex")
) camada4 (
	.clk(clk), .rst(rst),
	.x(a3), .valido_e(v3), .pronto_e(p3),
	.y(a4), .valido_s(v4), .pronto_s(p4)
);

// densa5: 100 -> 100, 100 MACs de 4 produtos por ciclo, 28 ciclos
densa #(
	.NE(100), .NS(100), .NM(100), .NP(4),
	.XB(10), .WB(11), .AB(29), .YB(10),
	.DESLOCA(10), .RELU(1),
	.PESOS("gerado/jet_larga_m2000/camada5_pesos.hex"), .VIES("gerado/jet_larga_m2000/camada5_vies.hex")
) camada5 (
	.clk(clk), .rst(rst),
	.x(a4), .valido_e(v4), .pronto_e(p4),
	.y(a5), .valido_s(v5), .pronto_s(p5)
);

// densa6: 100 -> 5, 5 MACs de 20 produtos por ciclo, 8 ciclos
densa #(
	.NE(100), .NS(5), .NM(5), .NP(20),
	.XB(10), .WB(11), .AB(29), .YB(9),
	.DESLOCA(10), .RELU(0),
	.PESOS("gerado/jet_larga_m2000/camada6_pesos.hex"), .VIES("gerado/jet_larga_m2000/camada6_vies.hex")
) camada6 (
	.clk(clk), .rst(rst),
	.x(a5), .valido_e(v5), .pronto_e(p5),
	.y(y), .valido_s(valido_s), .pronto_s(pronto_s)
);

endmodule
