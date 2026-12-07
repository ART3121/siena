`timescale 1ns / 1ps

// Confere rtl/adapters/link_sapho.v sozinho, sem processador e sem rede: os
// dois lados são modelos que seguem o protocolo e atrapalham de propósito.
//
//   quem escreve  faz o papel do toma do processador: inverte toma com a
//                 palavra em toma_dado, espera valeu ficar igual e, depois
//                 disso, estraga toma_dado. Oferece a primeira palavra do
//                 vetor seguinte sem esperar as saídas do anterior.
//   a rede        baixa x_pronto ao acaso, confere cada entrada (os XB bits
//                 de baixo da palavra, na ordem) e confere que a primeira de
//                 um vetor só chega depois de todas as saídas do anterior
//                 terem sido pegas. Depois da última entrada espera um tempo
//                 ao acaso e solta os grupos de saídas, colados ou com
//                 intervalo, com lixo nas posições que sobram do último grupo.
//   quem lê       faz o papel do cade: espera taqui diferente de cade, confere
//                 cade_dado (a saída com o sinal estendido, na ordem) e
//                 inverte cade, às vezes com atraso.
//
// Cada banco é uma combinação de palavra, ativação, MACs e saídas, e entre
// elas estão as dos conjuntos de demo_sapho_npu.py.

module link_sapho_banco #(
	parameter NB = 16, XB = 10, NM = 4, NS = 10, NE = 6, NV = 200, SEMENTE = 1
) (
	input             clk, rst,
	output reg        fim,
	output reg [31:0] erros
);

localparam NG = (NS + NM - 1) / NM;
localparam RECEBE = 0, PENSA = 1, SOLTA = 2;

// a palavra k do vetor n, e a saída j: bits espalhados, com e sem o de sinal
function [31:0] mistura (input integer a, input integer b);
	reg [31:0] m;
	begin
		m = a * 32'd1103515245 + b * 32'd40503 + SEMENTE * 32'd2654435761 + 32'd12345;
		m = m ^ (m >> 15);
		m = m * 32'd2246822519;
		mistura = m ^ (m >> 13);
	end
endfunction

function [31:0] acaso (input integer mascara);
	acaso = $random & mascara;
endfunction

reg           toma, cade, x_pronto, y_valido;
reg  [NB-1:0] toma_dado;
reg  [NM*XB-1:0] y_dado;
wire          valeu, taqui, x_valido;
wire [NB-1:0] cade_dado;
wire [XB-1:0] x_dado;

link_sapho #(.NB(NB), .XB(XB), .NM(NM), .NS(NS)) dut (
	.clk(clk), .rst(rst),
	.toma(toma), .valeu(valeu), .toma_dado(toma_dado),
	.cade(cade), .taqui(taqui), .cade_dado(cade_dado),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado)
);

// ---- quem escreve -----------------------------------------------------------
integer en, ek, espera_e;
reg     esperando;
always @ (posedge clk) begin
	if (rst) begin
		toma <= 0; toma_dado <= 0; esperando <= 0; en = 0; ek = 0; espera_e = 0;
	end else if (!esperando) begin
		if (en < NV) begin
			if (espera_e == 0) begin
				toma      <= ~toma;
				toma_dado <= mistura(en, ek);
				esperando <= 1;
			end else
				espera_e = espera_e - 1;
		end
	end else if (valeu == toma) begin
		esperando <= 0;
		toma_dado <= ~toma_dado;
		espera_e = acaso(3);
		ek = ek + 1;
		if (ek == NE) begin ek = 0; en = en + 1; end
	end
end

// ---- a rede -----------------------------------------------------------------
integer estado, rn, rk, pausa, g, m, lidas_total;
reg [31:0] v;
always @ (posedge clk) begin
	y_valido <= 0;
	if (rst) begin
		estado = RECEBE; rn = 0; rk = 0; pausa = 0; g = 0; x_pronto <= 0;
	end else begin
		x_pronto <= (estado == RECEBE) && acaso(3) != 0;
		case (estado)
		RECEBE: if (x_valido && x_pronto) begin
			v = mistura(rn, rk);
			if (x_dado !== v[XB-1:0]) begin
				erros = erros + 1;
				if (erros <= 10) $display("ERRO (banco %0d): entrada %0d do vetor %0d: %h, esperado %h", SEMENTE, rk, rn, x_dado, v[XB-1:0]);
			end
			if (rk == 0 && lidas_total != rn * NS) begin
				erros = erros + 1;
				if (erros <= 10) $display("ERRO (banco %0d): o vetor %0d entrou com %0d saídas pegas, de %0d", SEMENTE, rn, lidas_total, rn * NS);
			end
			rk = rk + 1;
			if (rk == NE) begin
				rk = 0; estado = PENSA; pausa = acaso(7); x_pronto <= 0;
			end
		end
		PENSA: if (pausa == 0) begin estado = SOLTA; g = 0; end else pausa = pausa - 1;
		SOLTA: if (pausa != 0) pausa = pausa - 1;
		else if (g == NG) begin
			estado = RECEBE; rn = rn + 1;
		end else begin
			for (m = 0; m < NM; m = m + 1) begin
				v = (g * NM + m < NS) ? mistura(rn + 1000, g * NM + m) : $random;
				y_dado[m*XB +: XB] <= v[XB-1:0];
			end
			y_valido <= 1;
			g = g + 1;
			pausa = (acaso(3) == 0) ? acaso(7) : 0;     // quase sempre colados
		end
		endcase
	end
end

// ---- quem lê ----------------------------------------------------------------
integer ln, lj, espera_l;
reg [31:0] w;
always @ (posedge clk) begin
	if (rst) begin
		cade <= 0; fim <= 0; erros = 0; ln = 0; lj = 0; espera_l = 0; lidas_total = 0;
	end else if (taqui != cade) begin
		if (espera_l != 0)
			espera_l = espera_l - 1;
		else begin
			w = mistura(ln + 1000, lj);
			if (cade_dado !== {{(NB-XB){w[XB-1]}}, w[XB-1:0]}) begin
				erros = erros + 1;
				if (erros <= 10) $display("ERRO (banco %0d): saída %0d do vetor %0d: %h, esperado %h", SEMENTE, lj, ln, cade_dado, {{(NB-XB){w[XB-1]}}, w[XB-1:0]});
			end
			cade <= ~cade;
			lidas_total = lidas_total + 1;
			espera_l = (acaso(3) == 0) ? acaso(31) : 0;
			lj = lj + 1;
			if (lj == NS) begin
				lj = 0; ln = ln + 1;
				if (ln == NV) fim <= 1;
			end
		end
	end
end

endmodule


module link_sapho_tb;

localparam NBANCOS = 7, LIMITE = 200000;

reg clk = 0, rst = 1;
wire [NBANCOS-1:0] fim;
wire [31:0] erros [0:NBANCOS-1];

always #5 clk = ~clk;

// as dos conjuntos: jet tagger com 1, 16 e 64 MACs, e a CNN com 1 e 16
link_sapho_banco #(.NB(13), .XB(13), .NM(1),  .NS(5),  .NE(16), .SEMENTE(1)) b0 (clk, rst, fim[0], erros[0]);
link_sapho_banco #(.NB(13), .XB(13), .NM(16), .NS(5),  .NE(16), .SEMENTE(2)) b1 (clk, rst, fim[1], erros[1]);
link_sapho_banco #(.NB(32), .XB(13), .NM(64), .NS(5),  .NE(16), .SEMENTE(3)) b2 (clk, rst, fim[2], erros[2]);
link_sapho_banco #(.NB(18), .XB(18), .NM(1),  .NS(1),  .NE(7),  .SEMENTE(4)) b3 (clk, rst, fim[3], erros[3]);
link_sapho_banco #(.NB(32), .XB(18), .NM(16), .NS(1),  .NE(7),  .SEMENTE(5)) b4 (clk, rst, fim[4], erros[4]);
// vários grupos, com o último pela metade
link_sapho_banco #(.NB(16), .XB(10), .NM(4),  .NS(10), .NE(6),  .SEMENTE(6)) b5 (clk, rst, fim[5], erros[5]);
link_sapho_banco #(.NB(20), .XB(9),  .NM(2),  .NS(7),  .NE(3),  .SEMENTE(7)) b6 (clk, rst, fim[6], erros[6]);

integer ciclo = 0, i, total;

initial begin
	repeat (3) @(negedge clk);
	rst = 0;
end

always @ (posedge clk) begin
	ciclo = ciclo + 1;
	if (&fim || ciclo > LIMITE) begin
		total = 0;
		for (i = 0; i < NBANCOS; i = i + 1) total = total + erros[i];
		if (&fim && total == 0) begin
			$display("link_sapho_tb: PASSOU, %0d bancos de 200 vetores, %0d ciclos", NBANCOS, ciclo);
			$finish;
		end else begin
			$display("link_sapho_tb: FALHOU, %0d erros, bancos que terminaram: %b, %0d ciclos", total, fim, ciclo);
			$fatal(1);
		end
	end
end

endmodule
