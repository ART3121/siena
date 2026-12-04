`timescale 1ns / 1ps

// Escrito por modelo/gera_dedicado.py a partir de tb/rede_serie_tb.v.modelo: não editar.
//
// Confere o circuito dedicado em série da rede jet_podada contra o modelo de
// referência: entrega as entradas de cada jato uma por ciclo e confere as
// saídas, que saem em grupos de NM. Para não gravar a onda: vvp ... +semonda
`include "gerado/jet_podada_serie_m1_esparsa/rede.v"

module rede_tb;

localparam NV = 30, NE = 16, NS = 5, XB = 13, NM = 1;

reg clk = 0, rst = 1;
reg                  x_valido = 0;
reg  signed [XB-1:0] x_dado = 0;
wire                 x_pronto, y_valido, fim;
wire [NM*XB-1:0]     y_dado;

rede_jet_podada dut (
	.clk(clk), .rst(rst),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

reg [XB-1:0] vx [0:NV*NE-1];
reg [XB-1:0] vy [0:NV*NS-1];

integer n, k, j;
integer erros = 0, ciclos = 0, latencia = 0;

always #5 clk = ~clk;
always @ (posedge clk) ciclos = ciclos + 1;

initial begin
	if (!$test$plusargs("semonda")) begin
		$dumpfile("rede_tb.fst");
		$dumpvars(0, rede_tb);
	end
	$readmemh("gerado/jet_podada_serie_m1_esparsa/rede_x.hex", vx);
	$readmemh("gerado/jet_podada_serie_m1_esparsa/rede_y.hex", vy);
	repeat (3) @(negedge clk);
	rst = 0;
	repeat (2) @(negedge clk);
	for (n = 0; n < NV; n = n + 1) begin
		ciclos = 0;
		for (k = 0; k < NE; k = k + 1) begin
			x_valido = 1;
			x_dado   = vx[n*NE + k];
			while (!x_pronto) @(negedge clk);
			@(negedge clk);
		end
		x_valido = 0;
		for (j = 0; j < NS; j = j + 1) begin
			if (j % NM == 0) begin
				if (j != 0) @(negedge clk);
				while (!y_valido) @(negedge clk);
			end
			if (y_dado[(j % NM)*XB +: XB] !== vy[n*NS + j]) begin
				erros = erros + 1;
				if (erros <= 10)
					$display("ERRO no jato %0d, saída %0d: %h, esperado %h",
					         n, j, y_dado[(j % NM)*XB +: XB], vy[n*NS + j]);
			end
		end
		while (!fim) @(negedge clk);
		@(negedge clk);
		latencia = ciclos;
	end
	if (erros == 0) begin
		$display("rede_tb: PASSOU, %0d jatos, latência de %0d ciclos, um jato a cada %0d ciclos",
		         NV, latencia, latencia);
		$finish;
	end else begin
		$display("rede_tb: FALHOU, %0d erros", erros);
		$fatal(1);
	end
end

endmodule
