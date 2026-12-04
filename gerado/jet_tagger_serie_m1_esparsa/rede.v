`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede jet_tagger em série: as camadas uma depois da outra no mesmo hardware, com a rede fixa em memória.
// 1 MACs, pulando os pesos nulos. Latência: 4261 ciclos da primeira entrada ao fim.
// As entradas chegam uma por ciclo; as 5 saídas saem em grupos de 1 (ver rtl/npu.v).
module rede_jet_tagger (
	input  clk, rst,
	input  x_valido,
	input  signed [12:0] x_dado,
	output x_pronto,
	output y_valido,
	output [12:0] y_dado,
	output fim
);

npu #(
	.XB(13), .WB(16), .AB(36), .AMAX(64), .PMAX(8192), .VMAX(256), .LMAX(4), .SB(6), .TEM_RELU(1), .TEM_CONV(0), .DESLOCA_FIXO(10), .NM(1), .ESPARSA(1), .TEM_PREENCHE(0), .TEM_VIES_POS(0),
	.N_ENTRADAS(16),
	.CMD_ARQ("gerado/jet_tagger_serie_m1_esparsa/comandos.hex"), .PESOS_ARQ("gerado/jet_tagger_serie_m1_esparsa/pesos.hex"), .VIES_ARQ("gerado/jet_tagger_serie_m1_esparsa/vies.hex")
) rede (
	.clk(clk), .rst(rst),
	.cfg_escreve(1'b0), .cfg_qual(2'd0), .cfg_ender(24'd0), .cfg_dado(36'd0),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

endmodule
