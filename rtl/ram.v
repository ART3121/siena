`timescale 1ns / 1ps

// Memória com uma porta de escrita e uma de leitura. A leitura é registrada:
// o dado do endereço posto num ciclo sai no seguinte. Ler e escrever o mesmo
// endereço no mesmo ciclo devolve a palavra antiga.
//
// A palavra tem FAIXAS faixas de BITS bits, e cada faixa tem o seu sinal de
// escrita: dá para escrever uma faixa só ou todas de uma vez.
//
// Com ARQUIVO, a memória começa com o conteúdo do .hex (uma palavra inteira
// por linha) e é uma memória só; sem escrita, é uma ROM. Sem ARQUIVO, cada
// faixa é uma memória separada: um bloco de memória de FPGA tem um sinal de
// escrita só, e com as faixas juntas a síntese gasta blocos demais para dar
// um sinal a cada uma (visto no Yosys, medidas/sintese.md).
module ram #(parameter BITS = 16, FAIXAS = 1, PALAVRAS = 256, ARQUIVO = "") (
	input                             clk,
	input      [FAIXAS-1:0]           escreve,
	input      [$clog2(PALAVRAS)-1:0] ender_e,
	input      [FAIXAS*BITS-1:0]      dado_e,
	input      [$clog2(PALAVRAS)-1:0] ender_l,
	output     [FAIXAS*BITS-1:0]      dado_l
);

genvar f;
generate
	if (ARQUIVO != "") begin : inteira
		reg [FAIXAS*BITS-1:0] mem [0:PALAVRAS-1];
		reg [FAIXAS*BITS-1:0] lido;

		initial $readmemh(ARQUIVO, mem);

		for (f = 0; f < FAIXAS; f = f + 1) begin : faixas
			always @ (posedge clk)
				if (escreve[f]) mem[ender_e][f*BITS +: BITS] <= dado_e[f*BITS +: BITS];
		end

		always @ (posedge clk) lido <= mem[ender_l];
		assign dado_l = lido;
	end else begin : separada
		for (f = 0; f < FAIXAS; f = f + 1) begin : faixas
			reg [BITS-1:0] mem [0:PALAVRAS-1];
			reg [BITS-1:0] lido;

			always @ (posedge clk) begin
				if (escreve[f]) mem[ender_e] <= dado_e[f*BITS +: BITS];
				lido <= mem[ender_l];
			end

			assign dado_l[f*BITS +: BITS] = lido;
		end
	end
endgenerate

endmodule
