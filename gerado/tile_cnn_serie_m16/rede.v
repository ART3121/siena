`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py: não editar.
// Rede tile_cnn em série: as camadas uma depois da outra no mesmo hardware, com a rede fixa em memória.
// 16 MACs. Latência: 1377 ciclos da primeira entrada ao fim.
// As entradas chegam uma por ciclo; as 1 saídas saem em grupos de 16 (ver rtl/npu.v).
module rede_tile_cnn (
	input  clk, rst,
	input  x_valido,
	input  signed [17:0] x_dado,
	output x_pronto,
	output y_valido,
	output [287:0] y_dado,
	output fim
);

npu #(
	.XB(18), .WB(20), .AB(47), .AMAX(256), .PMAX(1024), .VMAX(16), .LMAX(8), .SB(6), .TEM_RELU(1), .TEM_CONV(1), .DESLOCA_FIXO(14), .NM(16), .ESPARSA(0), .TEM_PREENCHE(1), .TEM_VIES_POS(1),
	.N_ENTRADAS(7),
	.CMD_ARQ("gerado/tile_cnn_serie_m16/comandos.hex"), .PESOS_ARQ("gerado/tile_cnn_serie_m16/pesos.hex"), .VIES_ARQ("gerado/tile_cnn_serie_m16/vies.hex")
) rede (
	.clk(clk), .rst(rst),
	.cfg_escreve(1'b0), .cfg_qual(2'd0), .cfg_ender(24'd0), .cfg_dado(47'd0),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

endmodule
