`timescale 1ns / 1ps

// Adaptador do link do SAPHO para uma rede gerada: o processador entrega as
// entradas com toma e pega as saídas com cade, e a rede não muda.
//
// O link é o do YANC 9.1 (docs/multiprocessor.md, docs/design/toma-and-cade.md).
// Em cada sentido, cada lado é dono de um bit de nível: quem escreve inverte T
// ao oferecer uma palavra, quem lê inverte C ao pegar, e há palavra esperando
// enquanto T for diferente de C. O adaptador faz o papel do parceiro:
//
//   toma, valeu, toma_dado   o processador escreve: toma é o T dele, valeu é
//                            o meu C, e a palavra fica em toma_dado enquanto
//                            ele espera
//   cade, taqui, cade_dado   o processador lê: taqui é o meu T, cade é o C
//                            dele, e a palavra fica em cade_dado até ele pegar
//
// Os nomes são os dos pinos do processador; para o link 0, toma_0, valeu_0,
// cade_0, taqui_0, cade_dado_0 e toma_dado.
//
// Do lado da rede, a interface de rtl/core/npu.v: x_valido, x_dado e x_pronto na
// entrada; y_valido e y_dado na saída (o fim da rede não é usado aqui).
//
// Entrada: a palavra que o processador oferece vai direto à rede (os XB bits
// de baixo), e o adaptador só diz "peguei" (valeu) quando a rede aceitou. Não
// há registro no caminho: x_dado é o barramento de saída do processador.
//
// Saída: a rede entrega as saídas em grupos de NM, um por ciclo de y_valido,
// e não espera ninguém. O adaptador guarda os grupos e oferece as NS saídas
// uma por vez, na ordem, com o sinal estendido para NB bits. Enquanto houver
// saída guardada, a rede não recebe entrada: o programa pega as NS saídas de
// uma janela antes de mandar a seguinte. Mandar antes disso trava os dois
// lados, e ninguém avisa; é responsabilidade do programa, como no link.
//
// Mesmo relógio do processador. O programa pode usar as formas _sync
// (toma_sync, cade_sync), que dispensam os sincronizadores do lado dele; as
// formas comuns também funcionam, com mais ciclos por palavra. A ideia de dois
// relógios, um para o processador e outro para a rede, está em dois_relogios.md.
module link_sapho #(
	parameter NB = 32,                      // a palavra do processador (#NUBITS), pelo menos XB
	parameter XB = 14,                      // os bits de uma ativação da rede
	parameter NM = 1,                       // saídas por grupo (os MACs da rede, potência de 2)
	parameter NS = 5                        // saídas da rede
) (
	input                    clk, rst,
	input                    toma,
	output reg               valeu,
	input      [NB-1:0]      toma_dado,
	input                    cade,
	output reg               taqui,
	output     [NB-1:0]      cade_dado,
	output                   x_valido,
	output     [XB-1:0]      x_dado,
	input                    x_pronto,
	input                    y_valido,
	input      [NM*XB-1:0]   y_dado
);

localparam MB = $clog2(NM);                     // bits da posição dentro de um grupo
localparam NG = (NS + NM - 1) / NM;             // grupos de saídas
localparam LG = (NS < NM) ? NS : NM;            // saídas que se guardam de cada grupo
localparam SW = (NS > 1) ? $clog2(NS) : 1;      // bits do índice de uma saída
localparam GW = $clog2(NG + 1);                 // bits do número de grupos guardados

reg  [GW-1:0]    ge;                        // grupos guardados
reg  [SW-1:0]    lidas;                     // a saída da vez
reg              ofereci;                   // a saída da vez está em cade_dado, esperando o processador
reg  [LG*XB-1:0] lido;                      // o grupo da saída da vez

wire [SW-1:0]    gl  = lidas >> MB;                             // o grupo da saída da vez
wire [SW-1:0]    pos = lidas & ((1 << MB) - 1);                 // e a posição dela no grupo
wire [XB-1:0]    palavra = lido[pos*XB +: XB];

// ---- do processador para a rede ---------------------------------------------
assign x_valido = (toma != valeu) & (ge == 0);
assign x_dado   = toma_dado[XB-1:0];

always @ (posedge clk) begin
	if (rst)                      valeu <= 1'b0;
	else if (x_valido & x_pronto) valeu <= toma;
end

// ---- da rede para o processador ---------------------------------------------
assign cade_dado = {{(NB-XB){palavra[XB-1]}}, palavra};

generate
	if (NG == 1) begin : um_grupo
		always @ (posedge clk) if (y_valido) lido <= y_dado[LG*XB-1:0];
	end else begin : grupos
		reg [LG*XB-1:0] guarda [0:NG-1];
		always @ (posedge clk) begin
			if (y_valido) guarda[ge] <= y_dado[LG*XB-1:0];
			lido <= guarda[gl];
		end
	end
endgenerate

// A oferta e lido mudam na mesma borda: no primeiro ciclo em que o processador
// pode ver taqui invertido, lido já tem o grupo da saída da vez.
wire pegou = ofereci & (taqui == cade);         // o processador pegou a saída da vez

always @ (posedge clk) begin
	if (rst) begin
		taqui   <= 1'b0;
		ge      <= 0;
		lidas   <= 0;
		ofereci <= 1'b0;
	end else begin
		if (y_valido) ge <= ge + 1'b1;
		if (!ofereci) begin
			if (gl < ge) begin                      // o grupo da saída da vez já está guardado
				taqui   <= ~taqui;
				ofereci <= 1'b1;
			end
		end else if (pegou) begin
			ofereci <= 1'b0;
			if (lidas == NS - 1) begin              // foi a última: a rede volta a receber
				lidas <= 0;
				ge    <= 0;
			end else
				lidas <= lidas + 1'b1;
		end
	end
end

endmodule
