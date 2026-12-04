`timescale 1ns / 1ps

// Camada densa com NM MACs de NP produtos por ciclo: y[j] = satura(relu((vies[j] + soma de w[j][k] * x[k]) >>> DESLOCA))
//
// A aritmética é a de modelo/densa.py, e o resultado tem que ser o mesmo bit
// a bit, para qualquer NM.
//
// NM e NP são o botão de multiplicadores: a camada tem NM * NP. Os NM MACs
// trabalham em paralelo, cada um na soma de uma saída: no grupo g, o MAC m
// calcula a saída g * NM + m. Cada MAC soma NP produtos por ciclo, sobre as
// mesmas NP entradas. São NG = teto(NS / NM) grupos de NC = teto(NE / NP)
// ciclos. Com NM = NP = 1 é um multiplicador percorrendo os NE * NS produtos;
// com NM = NS e NP = NE, a camada inteira em um ciclo. Onde NM não divide NS
// ou NP não divide NE, os pesos que sobram são nulos.
//
// Interface, nas duas pontas: dado, válido e pronto. A entrada é aceita no
// ciclo em que valido_e e pronto_e estão em 1, e fica guardada aqui dentro: x
// pode mudar depois. A saída vale enquanto valido_s está em 1, e é entregue
// no ciclo em que pronto_s também está. A camada só aceita outra entrada
// depois de entregar a saída.
//
// Tempo: NC * NG + 3 ciclos da entrada aceita até valido_s.
//
//   ciclo t      o contador põe o endereço g * NC + k na memória de pesos
//   ciclo t + 1  os NM * NP pesos saem da memória junto com as NP entradas (x1); os MACs
//                acumulam; o grupo vai à memória de vieses
//   ciclo t + 2  depois do último termo de um grupo, os acumuladores são
//                pós-processados, com os vieses do grupo, e guardados em y
//
// A entrada guardada roda NP posições por ciclo, então as entradas do ciclo saem
// sempre do mesmo lugar, sem multiplexador, e depois de NC ciclos está de novo no começo
// para o grupo seguinte. Cada saída j sabe de antemão o seu grupo (j / NM) e o
// seu MAC (j % NM): não há conta de índice no circuito.
//
// Um grupo segue o outro sem ciclo perdido: o primeiro termo entra nos MACs
// com clr.
//
// Memórias (modelo/gera_dedicado.py as escreve):
//   PESOS  NG * NC palavras de NM * NP * WB bits; a palavra g * NC + k tem os
//          pesos w[g * NM + m][k * NP + p], em (m * NP + p) * WB
//   VIES   NG palavras de NM * AB bits; a palavra g tem os vieses das saídas
//          g * NM + m, o do MAC 0 nos bits de baixo, com zeros onde não há saída
module densa #(
	parameter NE = 32, NS = 5,              // entradas e saídas
	parameter NM = 1,                       // MACs em paralelo, de 1 a NS
	parameter NP = 1,                       // produtos por ciclo em cada MAC, de 1 a NE
	parameter XB = 16, WB = 16,             // bits da entrada e do peso
	parameter AB = 40, YB = 16,             // bits do acumulador e da saída
	parameter DESLOCA = 10,                 // bits cortados do acumulador
	parameter RELU = 0,
	parameter PESOS = "", VIES = ""         // arquivos .hex
) (
	input                  clk, rst,
	input  [NE*XB-1:0]     x,               // x[k] em x[k*XB +: XB]
	input                  valido_e,
	output                 pronto_e,
	output reg [NS*YB-1:0] y,               // y[j] em y[j*YB +: YB]
	output reg             valido_s,
	input                  pronto_s
);

localparam NG = (NS + NM - 1) / NM;         // grupos de saídas
localparam NC = (NE + NP - 1) / NP;         // ciclos por grupo
localparam KB = (NC > 1) ? $clog2(NC) : 1;
localparam GB = (NG > 1) ? $clog2(NG) : 1;
localparam EB = (NC * NG > 1) ? $clog2(NC * NG) : 1;

// ---- sequenciador: percorre os NC ciclos de cada um dos NG grupos -----------
reg              ocupado;                   // contando
reg [KB-1:0]     k;                         // o ciclo dentro do grupo
reg [GB-1:0]     g;                         // o grupo
reg [EB-1:0]     ender;                     // g * NC + k
reg [NC*NP*XB-1:0] xr;                      // a entrada guardada, com zeros até NC * NP

wire [NC*NP*XB-1:0] rodado;                // xr com as entradas do ciclo seguinte embaixo
generate
	if (NC > 1) begin : roda
		assign rodado = {xr[NP*XB-1:0], xr[NC*NP*XB-1:NP*XB]};
	end else begin : fixo
		assign rodado = xr;
	end
endgenerate

wire espera;                                // do fim da contagem até o último grupo ser guardado
wire aceita   = valido_e & pronto_e;
wire ultimo_k = ({1'b0, k} == NC - 1);     // o bit a mais serve quando NC é potência de 2
wire ultimo_g = ({1'b0, g} == NG - 1);

assign pronto_e = ~ocupado & ~espera & ~valido_s;

always @ (posedge clk) begin
	if (rst) begin
		ocupado <= 0;
	end else if (aceita) begin
		ocupado <= 1;
		xr      <= {{(NC*NP-NE)*XB{1'b0}}, x};
		k       <= 0;
		g       <= 0;
		ender   <= 0;
	end else if (ocupado) begin
		ender <= ender + 1'b1;
		xr    <= rodado;
		k     <= ultimo_k ? {KB{1'b0}} : k + 1'b1;
		if (ultimo_k) begin
			g <= g + 1'b1;
			if (ultimo_g) ocupado <= 0;
		end
	end
end

// ---- ciclo t + 1: os pesos e a entrada chegam aos MACs ----------------------
wire [NM*NP*WB-1:0] w;

rom #(.BITS(NM * NP * WB), .PALAVRAS(NC * NG), .ARQUIVO(PESOS)) pesos (
	.clk(clk), .ender(ender), .dado(w)
);

reg                 v1, primeiro1, ultimo1;
reg [GB-1:0]        g1;
reg [NP*XB-1:0]     x1;

always @ (posedge clk) begin
	v1        <= rst ? 1'b0 : ocupado;
	primeiro1 <= (k == 0);
	ultimo1   <= ultimo_k;
	g1        <= g;
	x1        <= xr[NP*XB-1:0];
end

// ---- ciclo t + 2: viés, deslocamento, ReLU e saturação ----------------------
reg          fim2;                          // os acumuladores têm as somas inteiras do grupo g2
reg [GB-1:0] g2;

always @ (posedge clk) begin
	fim2 <= rst ? 1'b0 : v1 & ultimo1;
	g2   <= g1;
end

wire [NM*AB-1:0] vies;                      // os vieses do grupo g2

rom #(.BITS(NM * AB), .PALAVRAS(NG), .ARQUIVO(VIES)) vieses (
	.clk(clk), .ender(g1), .dado(vies)
);

localparam signed [AB-1:0] MAXIMO =  (1 <<< (YB - 1)) - 1;
localparam signed [AB-1:0] MINIMO = -(1 <<< (YB - 1));

wire [NM*YB-1:0] saturado;                  // a saída do MAC m em saturado[m*YB +: YB]

genvar m;
generate for (m = 0; m < NM; m = m + 1) begin : macs
	wire signed [AB-1:0] acc;

	macp #(.NP(NP), .XB(XB), .WB(WB), .AB(AB)) soma (
		.clk(clk), .clr(v1 & primeiro1), .en(v1), .x(x1), .w(w[m*NP*WB +: NP*WB]), .acc(acc)
	);

	wire signed [AB-1:0] com_vies  = acc + $signed(vies[m*AB +: AB]);
	wire signed [AB-1:0] deslocado = com_vies >>> DESLOCA;
	wire signed [AB-1:0] ativado   = (RELU != 0 && deslocado < 0) ? {AB{1'b0}} : deslocado;

	assign saturado[m*YB +: YB] = (ativado > MAXIMO) ? MAXIMO[YB-1:0] :
	                              (ativado < MINIMO) ? MINIMO[YB-1:0] : ativado[YB-1:0];
end endgenerate

assign espera = v1 | fim2;

// a saída j é do grupo j / NM e do MAC j % NM
genvar j;
generate for (j = 0; j < NS; j = j + 1) begin : saidas
	always @ (posedge clk)
		if (fim2 && g2 == j / NM) y[j*YB +: YB] <= saturado[(j % NM)*YB +: YB];
end endgenerate

always @ (posedge clk) begin
	if (rst)                      valido_s <= 0;
	else if (fim2 && g2 == NG-1)  valido_s <= 1;
	else if (pronto_s)            valido_s <= 0;
end

endmodule
