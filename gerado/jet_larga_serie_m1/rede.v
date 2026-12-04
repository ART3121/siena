`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_larga em série: as camadas uma depois da outra no mesmo hardware, com a rede fixa em memória.
// 1 MACs. Latência: 42140 ciclos da primeira entrada ao fim.
// As entradas chegam uma por ciclo; as 5 saídas saem em grupos de 1 (ver rtl/npu.v).
module rede_jet_larga (
	input  clk, rst,
	input  x_valido,
	input  signed [9:0] x_dado,
	output x_pronto,
	output y_valido,
	output [9:0] y_dado,
	output fim
);

npu #(
	.XB(10), .WB(12), .AB(30), .AMAX(128), .PMAX(65536), .VMAX(512), .LMAX(8), .SB(6), .TEM_RELU(1), .TEM_CONV(0), .DESLOCA_FIXO(10), .NM(1), .ESPARSA(0), .TEM_PREENCHE(0), .TEM_VIES_POS(0),
	.N_ENTRADAS(16),
	.CMD_ARQ("gerado/jet_larga_serie_m1/comandos.hex"), .PESOS_ARQ("gerado/jet_larga_serie_m1/pesos.hex"), .VIES_ARQ("gerado/jet_larga_serie_m1/vies.hex")
) rede (
	.clk(clk), .rst(rst),
	.cfg_escreve(1'b0), .cfg_qual(2'd0), .cfg_ender(24'd0), .cfg_dado(30'd0),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

endmodule
