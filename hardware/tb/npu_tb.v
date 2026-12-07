`timescale 1ns / 1ps

// Confere rtl/core/npu.v contra o modelo de referência, com mais de uma rede no
// mesmo hardware: para cada rede, carrega comandos, pesos e vieses pela porta
// de carga, passa os jatos de teste e confere cada saída. Entre uma rede e a
// outra só há um pulso de rst: as memórias são reescritas, o circuito é o mesmo.
// Para ver só o resultado, sem gravar a onda: vvp ... +semonda
//
// Segue o roteiro escrito por tools/compila_npu.py (o formato está lá), que
// também escolhe os parâmetros da NPU (npu_param.vh).
module npu_tb;

`include "tb/vectors/npu_param.vh"

reg clk = 0, rst = 1;
reg                 cfg_escreve = 0;
reg  [1:0]          cfg_qual = 0;
reg  [23:0]         cfg_ender = 0;
reg  [AB-1:0]       cfg_dado = 0;
reg                 x_valido = 0;
reg  signed [XB-1:0] x_dado = 0;
wire                x_pronto, y_valido, fim;
wire [NM*XB-1:0]    y_dado;

npu #(
	.XB(XB), .WB(WB), .AB(AB), .AMAX(AMAX), .PMAX(PMAX), .VMAX(VMAX), .LMAX(LMAX), .SB(SB),
	.TEM_RELU(TEM_RELU), .TEM_CONV(TEM_CONV), .DESLOCA_FIXO(DESLOCA_FIXO), .NM(NM), .ESPARSA(ESPARSA),
	.TEM_PREENCHE(TEM_PREENCHE), .TEM_VIES_POS(TEM_VIES_POS)
) dut (
	.clk(clk), .rst(rst),
	.cfg_escreve(cfg_escreve), .cfg_qual(cfg_qual), .cfg_ender(cfg_ender), .cfg_dado(cfg_dado),
	.x_valido(x_valido), .x_dado(x_dado), .x_pronto(x_pronto),
	.y_valido(y_valido), .y_dado(y_dado), .fim(fim)
);

reg [71:0] roteiro [0:NREG-1];
reg [3:0]  op;
reg [23:0] ender;
reg [43:0] dado;

integer n;
integer rede = 0, jatos = 0, palavras = 0;
integer erros = 0, erros_rede = 0;
integer ciclos = 0, ciclos_jato = 0;
reg     contando = 0;
reg     aberto = 0;                     // o grupo de saídas em y_dado ainda está sendo conferido

always #5 clk = ~clk;
always @ (posedge clk) if (contando) ciclos = ciclos + 1;

task resumo;
	if (rede > 0)
		$display("  rede %0d: %0d palavras carregadas, %0d jatos, %0d ciclos por jato, %0d erros",
		         rede, palavras, jatos, ciclos_jato, erros_rede);
endtask

initial begin
	if (!$test$plusargs("semonda")) begin
		$dumpfile("npu_tb.fst");
		$dumpvars(0, npu_tb);
	end
	$readmemh("tb/vectors/npu_roteiro.hex", roteiro);

	for (n = 0; n < NREG; n = n + 1) begin
		{op, ender, dado} = roteiro[n];
		case (op)
		4'd1, 4'd2, 4'd3: begin                 // carga: comando, peso ou viés
			cfg_escreve = 1;
			cfg_qual    = op[1:0] - 2'd1;
			cfg_ender   = ender;
			cfg_dado    = dado[AB-1:0];
			@(negedge clk);
			cfg_escreve = 0;
			palavras    = palavras + 1;
		end
		4'd8: begin                             // carga: quantas entradas a rede tem
			cfg_escreve = 1;
			cfg_qual    = 2'd3;
			cfg_ender   = 0;
			cfg_dado    = dado[AB-1:0];
			@(negedge clk);
			cfg_escreve = 0;
			palavras    = palavras + 1;
		end
		4'd4: begin                             // uma entrada
			if (!contando) begin
				contando = 1;
				ciclos   = 0;
			end
			x_valido = 1;
			x_dado   = dado[XB-1:0];
			while (!x_pronto) @(negedge clk);
			@(negedge clk);
			x_valido = 0;
		end
		4'd5: begin                             // uma saída esperada; elas saem em grupos de NM
			if (ender % NM == 0) begin
				if (aberto) @(negedge clk);
				while (!y_valido) @(negedge clk);
			end
			aberto = 1;
			if (y_dado[(ender % NM)*XB +: XB] !== dado[XB-1:0]) begin
				erros      = erros + 1;
				erros_rede = erros_rede + 1;
				if (erros <= 10)
					$display("ERRO na rede %0d, jato %0d, saída %0d: %h, esperado %h",
					         rede, jatos, ender, y_dado[(ender % NM)*XB +: XB], dado[XB-1:0]);
			end
		end
		4'd6: begin                             // fim do jato
			aberto = 0;
			while (!fim) @(negedge clk);
			@(negedge clk);
			contando    = 0;
			ciclos_jato = ciclos;
			jatos       = jatos + 1;
		end
		4'd7: begin                             // outra rede (ou, com endereço 1, o fim)
			resumo;
			rede       = rede + 1;
			jatos      = 0;
			palavras   = 0;
			erros_rede = 0;
			rst = 1;
			repeat (3) @(negedge clk);
			rst = 0;
			repeat (2) @(negedge clk);
		end
		default: begin
			$display("registro %0d do roteiro com operação desconhecida", n);
			$fatal(1);
		end
		endcase
	end

	if (erros == 0) begin
		$display("npu_tb: PASSOU, %0d redes no mesmo hardware", rede - 1);
		$finish;
	end else begin
		$display("npu_tb: FALHOU, %0d erros", erros);
		$fatal(1);
	end
end

endmodule
