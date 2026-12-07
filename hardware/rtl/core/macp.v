`timescale 1ns / 1ps

// MAC de NP produtos por ciclo: soma NP termos w * x de uma vez e acumula.
// Com NP = 1 é o mesmo que rtl/core/mac.v, e os sinais de controle são os dele:
//
//   clr com en   começa uma soma nova, já com os termos deste ciclo
//   clr sem en   zera o acumulador
//   en sozinho   acc <= acc + soma dos NP produtos
//
// x[p] em x[p*XB +: XB] e w[p] em w[p*WB +: WB]. AB tem que caber a soma
// inteira. Os NP produtos e a soma deles são feitos no mesmo ciclo, então o
// caminho combinacional cresce com NP.
module macp #(parameter NP = 1, XB = 16, WB = 16, AB = 40) (
	input                      clk, clr, en,
	input  [NP*XB-1:0]         x,
	input  [NP*WB-1:0]         w,
	output reg signed [AB-1:0] acc
);

reg signed [AB-1:0]    termos;
reg signed [XB-1:0]    xp;
reg signed [WB-1:0]    wp;
reg signed [XB+WB-1:0] prod;
integer p;

always @ (*) begin
	termos = 0;
	for (p = 0; p < NP; p = p + 1) begin
		xp     = x[p*XB +: XB];
		wp     = w[p*WB +: WB];
		prod   = wp * xp;
		termos = termos + {{(AB-XB-WB){prod[XB+WB-1]}}, prod};
	end
end

always @ (posedge clk) begin
	if (clr & en)  acc <= termos;
	else if (clr)  acc <= 0;
	else if (en)   acc <= acc + termos;
end

endmodule
