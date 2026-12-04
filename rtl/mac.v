`timescale 1ns / 1ps

// MAC em ponto fixo: multiplica e acumula, um termo por ciclo.
//
//   clr com en   começa uma soma nova, já com o termo deste ciclo
//   clr sem en   zera o acumulador
//   en sozinho   acc <= acc + w * x
//   nenhum       o acumulador fica como está
//
// Uma soma pode seguir a outra sem ciclo perdido: o primeiro termo da soma
// nova entra com clr. AB tem que caber a soma inteira (XB + WB + log2 do
// número de termos, mais um bit se o viés for somado depois): o acumulador
// não satura, dá a volta.
module mac #(parameter XB = 16, WB = 16, AB = 40) (
	input                      clk, clr, en,
	input  signed [XB-1:0]     x,
	input  signed [WB-1:0]     w,
	output reg signed [AB-1:0] acc
);

wire signed [XB+WB-1:0] prod = w * x;
wire signed [AB-1:0]    p    = {{(AB-XB-WB){prod[XB+WB-1]}}, prod};   // o produto com o sinal estendido

always @ (posedge clk) begin
	if (clr & en)  acc <= p;
	else if (clr)  acc <= 0;
	else if (en)   acc <= acc + p;
end

endmodule
