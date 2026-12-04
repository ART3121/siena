`timescale 1ns / 1ps

// Memória só de leitura, carregada de um arquivo .hex (um valor por linha).
// A leitura é registrada: o dado do endereço posto num ciclo sai no seguinte,
// que é a forma que as ferramentas mapeiam em bloco de RAM.
module rom #(parameter BITS = 16, PALAVRAS = 256, ARQUIVO = "") (
	input                             clk,
	input      [(PALAVRAS > 1 ? $clog2(PALAVRAS) : 1)-1:0] ender,
	output reg signed [BITS-1:0]      dado
);

reg [BITS-1:0] mem [0:PALAVRAS-1];

// sem arquivo (o módulo elaborado sozinho, com os parâmetros de fábrica), nada é lido
generate if (ARQUIVO != "") begin : carga
	initial $readmemh(ARQUIVO, mem);
end endgenerate

always @ (posedge clk) dado <= mem[ender];

endmodule
