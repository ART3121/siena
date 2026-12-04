`timescale 1ns / 1ps

// NPU: um motor de camadas densas e conv1D que roda a rede que estiver carregada.
//
// A rede não está no circuito. Está em três memórias: um comando por camada,
// os pesos e os vieses. Escritas pela porta de carga, trocar de rede é
// escrever outras palavras nelas, sem nova síntese. Os parâmetros dizem o
// tamanho da maior rede que cabe e que blocos existem (modelo/compila_npu.py
// os escolhe para um conjunto de redes e descreve o formato das memórias).
//
// A aritmética de cada camada é a de modelo/densa.py, com todas as ativações
// em XB bits: acc = soma de w * x; saída = satura(relu((acc + viés) >>> desloca)).
//
// Uso:
//   carga    cfg_escreve com cfg_qual (0 comando, 1 peso, 2 viés; com TEM_CONV,
//            3 o número de entradas da rede menos 1), cfg_ender e cfg_dado,
//            uma palavra por ciclo, com a NPU parada (x_pronto em 1). Com NM
//            MACs, o endereço de um peso ou de um viés é palavra * NM + faixa.
//   entrada  uma ativação por ciclo em x_dado, com x_valido, enquanto x_pronto
//            está em 1; ao receber a última entrada da rede, a NPU começa
//            sozinha
//   saída    as saídas da última camada, NM por vez em y_dado (a do MAC m em
//            y_dado[m*XB +: XB]), com y_valido em 1 por um ciclo para cada
//            grupo; fim fica em 1 por um ciclo depois do último
//
// Só o que as redes usam. Os parâmetros que ligam blocos:
//   TEM_RELU      a ReLU
//   DESLOCA_FIXO  se não for -1, o deslocador é fio e o comando perde o campo
//   TEM_CONV      a conv1D: a conta da densa repetida, com os mesmos pesos
//                 sobre uma janela das ativações que anda `passo` por posição
//   TEM_PREENCHE  o preenchimento nas pontas da conv1D ("same"): a janela
//                 anda sobre a sequência com ativações nulas antes e depois,
//                 e o que ela lê fora da sequência entra no MAC como zero. O
//                 produto por zero é feito: a conta leva os mesmos ciclos.
//   TEM_VIES_POS  o viés por posição da conv1D: a memória de vieses tem os
//                 grupos de cada posição em sequência, e o ponteiro não volta
//                 ao começo a cada posição (os pesos continuam sendo os mesmos)
//   NM            MACs em paralelo (potência de 2). Cada um faz a soma de uma
//                 saída, sobre a mesma ativação: as saídas saem em grupos de
//                 NM, e as memórias de pesos, de vieses e de ativações têm NM
//                 faixas por palavra
//   ESPARSA       pula os pesos nulos (só com NM = 1 e sem conv1D): a memória
//                 de pesos só tem os pesos não nulos, cada um com o índice da
//                 sua ativação e a marca de último da saída
//   CMD_ARQ, PESOS_ARQ, VIES_ARQ, N_ENTRADAS
//                 a rede fixa: as memórias começam com o conteúdo dos .hex e a
//                 porta de carga fica sem uso (modelo/gera_dedicado.py)
//
// As ativações ficam em uma memória de duas metades: cada camada lê de uma e
// escreve na outra, e as metades trocam de papel a cada camada.
//
// Tempo de uma inferência: as entradas, mais (posições * entradas * grupos + 4)
// ciclos por camada, com grupos = saídas / NM (a densa tem uma posição). Com
// ESPARSA, (pesos não nulos + 5) por camada, e toda saída conta pelo menos um.
// Dentro de uma camada, sem ESPARSA:
//   ciclo t      os contadores põem os endereços nas memórias
//   ciclo t + 1  os NM pesos e a ativação saem das memórias; os MACs acumulam
//   ciclo t + 2  depois do último termo de um grupo: viés, deslocamento,
//                ReLU e saturação, e as NM saídas são escritas na outra metade
// Com ESPARSA há um ciclo a mais, porque o endereço da ativação vem da
// memória de pesos.
module npu #(
	parameter XB = 14, WB = 16, AB = 40,    // bits das ativações, dos pesos e do acumulador
	parameter AMAX = 64,                    // maior número de ativações entre duas camadas
	parameter PMAX = 8192,                  // palavras da memória de pesos
	parameter VMAX = 256,                   // palavras da memória de vieses
	parameter LMAX = 8,                     // maior número de camadas
	parameter SB = 6,                       // bits do campo de deslocamento
	parameter TEM_RELU = 1,
	parameter TEM_CONV = 0,
	parameter DESLOCA_FIXO = -1,
	parameter NM = 1,
	parameter ESPARSA = 0,
	parameter TEM_PREENCHE = 0,
	parameter TEM_VIES_POS = 0,
	parameter N_ENTRADAS = 0,
	parameter CMD_ARQ = "", PESOS_ARQ = "", VIES_ARQ = ""
) (
	input                      clk, rst,
	input                      cfg_escreve,
	input  [1:0]               cfg_qual,
	input  [23:0]              cfg_ender,
	input  [AB-1:0]            cfg_dado,
	input                      x_valido,
	input  signed [XB-1:0]     x_dado,
	output                     x_pronto,
	output reg                 y_valido,
	output reg [NM*XB-1:0]     y_dado,
	output reg                 fim
);

localparam KB = $clog2(AMAX), PB = $clog2(PMAX), VB = $clog2(VMAX), LB = $clog2(LMAX);
localparam MB = $clog2(NM);                     // bits que escolhem a faixa
localparam GB = KB - MB;                        // bits do endereço de uma palavra de ativações
localparam PW = (ESPARSA != 0) ? WB + KB + 1 : WB;  // bits de uma faixa da memória de pesos
localparam DB = (DESLOCA_FIXO < 0) ? SB : 0;    // bits do campo de deslocamento no comando
localparam RB = (TEM_RELU != 0) ? 1 : 0;        // bits do campo de ReLU
localparam EB = (TEM_CONV != 0 && TEM_PREENCHE != 0) ? 2*KB + 1 : 0;   // campos do preenchimento
localparam UB = (TEM_CONV != 0 && TEM_VIES_POS != 0) ? 1 : 0;          // o bit do viés por posição
localparam OB = (TEM_CONV != 0) ? 2*KB + EB + UB : 0;   // bits dos campos da conv1D: posições, passo e os dois acima
localparam CB = 2*KB + OB + DB + RB + 1;        // bits de um comando
localparam BB = (EB != 0) ? KB + 1 : KB;        // bits do início da janela: com preenchimento, passa de AMAX

localparam RECEBE = 2'd0, RODA = 2'd1, ESVAZIA = 2'd2;

// ---- estado -----------------------------------------------------------------
reg [1:0]    estado;
reg [LB-1:0] camada;
reg          metade;                        // a metade da memória de ativações que a camada lê
reg [KB-1:0] k, j;                          // a entrada e o grupo de saídas do ciclo t
reg [PB-1:0] pp;                            // a próxima palavra de pesos
reg [VB-1:0] vp;                            // a palavra de vieses do grupo j
reg [KB-1:0] cnt;                           // entradas já recebidas
reg [1:0]    esv;                           // ciclos em ESVAZIA

wire inicio = (estado == RECEBE) | (estado == ESVAZIA && esv == 2'd3);     // uma camada vai começar

// ---- a carga: a faixa e a palavra de um endereço ----------------------------
wire [NM-1:0] cfg_faixa;
wire [23:0]   cfg_palavra;
generate
	if (NM > 1) begin : carga_faixas
		assign cfg_faixa   = {{(NM-1){1'b0}}, 1'b1} << cfg_ender[MB-1:0];
		assign cfg_palavra = cfg_ender >> MB;
	end else begin : carga_simples
		assign cfg_faixa   = 1'b1;
		assign cfg_palavra = cfg_ender;
	end
endgenerate

// ---- o comando da camada ----------------------------------------------------
wire [CB-1:0] cmd;
wire [CB-1:0] cfg_cmd;

// um comando mais largo que a porta de carga só existe com a rede fixa em memória
generate
	if (CB <= AB) begin : cmd_cabe
		assign cfg_cmd = cfg_dado[CB-1:0];
	end else begin : cmd_largo
		assign cfg_cmd = {{(CB-AB){1'b0}}, cfg_dado};
	end
endgenerate

ram #(.BITS(CB), .PALAVRAS(LMAX), .ARQUIVO(CMD_ARQ)) comandos (
	.clk(clk),
	.escreve(cfg_escreve && cfg_qual == 2'd0), .ender_e(cfg_ender[LB-1:0]), .dado_e(cfg_cmd),
	.ender_l(camada), .dado_l(cmd)
);

wire [KB-1:0] ne_m1   = cmd[KB-1:0];        // entradas de uma conta, menos 1
wire [KB-1:0] ng_m1   = cmd[2*KB-1:KB];     // grupos de NM saídas, menos 1
wire          ultima  = cmd[CB-1];

wire ultimo_k = (k == ne_m1);
wire ultimo_j = (j == ng_m1);
wire fim_pos  = (estado == RODA) & ultimo_k & ultimo_j;     // o último produto de uma posição

// ---- conv1D: a janela que anda ----------------------------------------------
wire          ultima_pos;                   // a posição em curso é a última da camada
wire [KB-1:0] janela;                       // onde a janela começa nas ativações
wire [KB-1:0] entradas_m1;                  // entradas da rede, menos 1
wire [PB-1:0] pp_ini;                       // a primeira palavra de pesos da camada
wire [VB-1:0] vp_ini;                       // a primeira palavra de vieses da camada
wire          zera;                         // a ativação lida caiu no preenchimento: entra como zero

generate
	if (TEM_CONV != 0) begin : com_conv
		wire [KB-1:0] np_m1 = cmd[3*KB-1:2*KB];
		wire [KB-1:0] passo = cmd[4*KB-1:3*KB];
		reg  [KB-1:0] pos;
		reg  [BB-1:0] base;                     // onde a janela começa, contando o preenchimento
		reg  [PB-1:0] pp0;
		reg  [VB-1:0] vp0;

		always @ (posedge clk) begin
			if (inicio) begin
				pos  <= 0;
				base <= 0;
				pp0  <= pp;
				vp0  <= vp;
			end else if (fim_pos) begin
				pos  <= pos + 1'b1;
				base <= base + passo;
			end
		end

		assign ultima_pos = (pos == np_m1);
		assign pp_ini     = pp0;
		assign vp_ini     = vp0;

		if (TEM_PREENCHE != 0) begin : com_preenche
			wire [KB-1:0] pre   = cmd[5*KB-1:4*KB];         // ativações nulas antes da sequência
			wire [KB:0]   acaba = cmd[6*KB:5*KB];           // o preenchimento mais as ativações da sequência
			wire [KB:0]   idx   = base + k;                 // a ativação do ciclo, contando o preenchimento
			// janela + k dá idx - pre, o índice na memória (só vale dentro da sequência)
			assign janela = base[KB-1:0] - pre;
			// um ciclo depois, junto com a ativação que a memória entrega
			reg fora1;
			always @ (posedge clk) fora1 <= (idx < {1'b0, pre}) | (idx >= acaba);
			assign zera = fora1;
		end else begin : sem_preenche
			assign janela = base;
			assign zera   = 1'b0;
		end

		// o número de entradas da rede: fixo, ou carregado
		if (N_ENTRADAS != 0) begin : entradas_fixas
			assign entradas_m1 = N_ENTRADAS - 1;
		end else begin : entradas_carregadas
			reg [KB-1:0] n_ent;
			always @ (posedge clk)
				if (cfg_escreve && cfg_qual == 2'd3) n_ent <= cfg_dado[KB-1:0];
			assign entradas_m1 = n_ent;
		end
	end else begin : sem_conv
		assign ultima_pos  = 1'b1;
		assign janela      = {KB{1'b0}};
		assign entradas_m1 = (N_ENTRADAS != 0) ? N_ENTRADAS - 1 : ne_m1;
		assign pp_ini      = {PB{1'b0}};
		assign vp_ini      = {VB{1'b0}};
		assign zera        = 1'b0;
	end
endgenerate

wire volta = fim_pos & ~ultima_pos;         // outra posição: os mesmos pesos de novo
wire volta_vp;                              // e os mesmos vieses, se a camada não tem um por posição

generate
	if (UB != 0) begin : com_vies_pos
		assign volta_vp = volta & ~cmd[4*KB+EB];
	end else begin : sem_vies_pos
		assign volta_vp = volta;
	end
endgenerate

wire parar;                                 // ESPARSA: a última palavra de pesos da camada passou

// ---- sequenciador -----------------------------------------------------------
assign x_pronto = (estado == RECEBE);
wire   recebe   = x_valido & x_pronto;

always @ (posedge clk) begin
	fim <= 0;
	if (rst) begin
		estado <= RECEBE;
		camada <= 0;
		metade <= 0;
		cnt    <= 0;
		pp     <= 0;
		vp     <= 0;
	end else case (estado)
	RECEBE: if (recebe) begin
		cnt <= cnt + 1'b1;
		if (cnt == entradas_m1) begin
			estado <= RODA;
			k      <= 0;
			j      <= 0;
		end
	end
	RODA: if (ESPARSA != 0) begin
		// as palavras de pesos passam em fila; quem diz onde a camada acaba é a marca nelas
		if (parar) begin
			estado <= ESVAZIA;
			esv    <= 0;
		end else
			pp <= pp + 1'b1;
	end else begin
		pp <= volta ? pp_ini : pp + 1'b1;
		k  <= ultimo_k ? {KB{1'b0}} : k + 1'b1;
		if (ultimo_k) begin
			vp <= volta_vp ? vp_ini : vp + 1'b1;
			j  <= ultimo_j ? {KB{1'b0}} : j + 1'b1;
			if (ultimo_j & ultima_pos) begin
				estado <= ESVAZIA;
				esv    <= 0;
			end
		end
	end
	// espera os últimos estágios terminarem e o comando seguinte sair da memória
	ESVAZIA: begin
		esv <= esv + 1'b1;
		if (esv == 2'd2) begin
			fim <= ultima;
			if (ultima) begin
				camada <= 0;
				metade <= 0;
				cnt    <= 0;
				pp     <= 0;
				vp     <= 0;
			end else begin
				camada <= camada + 1'b1;
				metade <= ~metade;
			end
		end
		if (esv == 2'd3) begin
			estado <= ultima ? RECEBE : RODA;
			k      <= 0;
			j      <= 0;
		end
	end
	default: estado <= RECEBE;
	endcase
end

// ---- as memórias de pesos, de vieses e de ativações -------------------------
wire [NM*PW-1:0] w;                         // a palavra de pesos
wire [NM*AB-1:0] vies;                      // a palavra de vieses
wire [NM*XB-1:0] ativ;                      // a palavra de ativações
wire [XB-1:0]    a;                         // a ativação escolhida nela
wire [KB-1:0]    le;                        // o índice da ativação a ler
wire [VB-1:0]    vies_ender;
wire             fim_soma;                  // os acumuladores têm as somas inteiras de um grupo
wire [NM*XB-1:0] saturado;                  // as saídas do grupo
reg  [GB-1:0]    ee;                        // a palavra onde o próximo grupo de saídas é escrito

ram #(.BITS(PW), .FAIXAS(NM), .PALAVRAS(PMAX), .ARQUIVO(PESOS_ARQ)) pesos (
	.clk(clk),
	.escreve({NM{cfg_escreve && cfg_qual == 2'd1}} & cfg_faixa),
	.ender_e(cfg_palavra[PB-1:0]), .dado_e({NM{cfg_dado[PW-1:0]}}),
	.ender_l(pp), .dado_l(w)
);

ram #(.BITS(AB), .FAIXAS(NM), .PALAVRAS(VMAX), .ARQUIVO(VIES_ARQ)) vieses (
	.clk(clk),
	.escreve({NM{cfg_escreve && cfg_qual == 2'd2}} & cfg_faixa),
	.ender_e(cfg_palavra[VB-1:0]), .dado_e({NM{cfg_dado}}),
	.ender_l(vies_ender), .dado_l(vies)
);

// a ativação de índice n está na palavra n / NM, faixa n % NM
wire [NM-1:0]  cnt_faixa;
wire [GB-1:0]  cnt_palavra, le_palavra;

generate
	if (NM > 1) begin : ativ_faixas
		reg [MB-1:0] le_faixa1;
		always @ (posedge clk) le_faixa1 <= le[MB-1:0];
		assign cnt_faixa   = {{(NM-1){1'b0}}, 1'b1} << cnt[MB-1:0];
		assign cnt_palavra = cnt[KB-1:MB];
		assign le_palavra  = le[KB-1:MB];
		assign a           = ativ[le_faixa1*XB +: XB];
	end else begin : ativ_simples
		assign cnt_faixa   = 1'b1;
		assign cnt_palavra = cnt;
		assign le_palavra  = le;
		assign a           = ativ;
	end
endgenerate

ram #(.BITS(XB), .FAIXAS(NM), .PALAVRAS(2 * AMAX / NM)) ativacoes (
	.clk(clk),
	.escreve(recebe ? cnt_faixa : {NM{fim_soma}}),
	.ender_e(recebe ? {1'b0, cnt_palavra} : {~metade, ee}),
	.dado_e(recebe ? {NM{x_dado}} : saturado),
	.ender_l({metade, le_palavra}), .dado_l(ativ)
);

// as saídas de uma camada vão em sequência, de todas as posições
always @ (posedge clk) begin
	if (inicio)        ee <= 0;
	else if (fim_soma) ee <= ee + 1'b1;
end

// ---- os MACs ----------------------------------------------------------------
wire [NM*AB-1:0] acc;

generate
	if (ESPARSA != 0) begin : esparsa
		// ciclo t + 1: a palavra de pesos traz o peso, o índice da ativação e a marca de último
		wire [KB-1:0] ks      = w[WB +: KB];
		wire          ultimos = w[WB+KB];
		reg           vs, primeiros;            // a palavra vale; é a primeira de uma saída
		reg [KB-1:0]  js;                       // a saída da palavra
		reg [VB-1:0]  vps, vps2;                // o viés da saída
		// ciclo t + 2: a ativação chega ao MAC, com o peso guardado
		reg           v2, primeiro2, ultimo2;
		reg [WB-1:0]  w2;
		reg           fim3;

		assign parar = vs & ultimos & (js == ng_m1);
		assign le    = ks;

		always @ (posedge clk) begin
			vs <= rst ? 1'b0 : (estado == RODA) & ~parar;
			if (inicio) begin
				js        <= 0;
				primeiros <= 1;
			end else if (vs) begin
				primeiros <= ultimos;
				if (ultimos) js <= js + 1'b1;
			end
			if (estado == RECEBE)  vps <= 0;
			else if (vs & ultimos) vps <= vps + 1'b1;
			vps2      <= vps;
			v2        <= rst ? 1'b0 : vs;
			primeiro2 <= primeiros;
			ultimo2   <= ultimos;
			w2        <= w[WB-1:0];
			fim3      <= rst ? 1'b0 : v2 & ultimo2;
		end

		mac #(.XB(XB), .WB(WB), .AB(AB)) soma (
			.clk(clk), .clr(v2 & primeiro2), .en(v2), .x(a), .w(w2), .acc(acc)
		);

		assign vies_ender = vps2;
		assign fim_soma   = fim3;
	end else begin : cheia
		// ciclo t + 1: os pesos e a ativação chegam aos MACs
		reg          v1, primeiro1, ultimo1;
		reg [VB-1:0] vp1;
		reg          fim2;

		assign parar = 1'b0;
		assign le    = janela + k;

		always @ (posedge clk) begin
			v1        <= rst ? 1'b0 : (estado == RODA);
			primeiro1 <= (k == 0);
			ultimo1   <= ultimo_k;
			vp1       <= vp;
			fim2      <= rst ? 1'b0 : v1 & ultimo1;
		end

		// o que a janela lê no preenchimento entra como zero (sem preenchimento, zera é a constante 0)
		wire [XB-1:0] a_mac = zera ? {XB{1'b0}} : a;

		genvar m;
		for (m = 0; m < NM; m = m + 1) begin : macs
			mac #(.XB(XB), .WB(WB), .AB(AB)) soma (
				.clk(clk), .clr(v1 & primeiro1), .en(v1), .x(a_mac), .w(w[m*WB +: WB]), .acc(acc[m*AB +: AB])
			);
		end

		assign vies_ender = vp1;
		assign fim_soma   = fim2;
	end
endgenerate

// ---- viés, deslocamento, ReLU e saturação -----------------------------------
localparam signed [AB-1:0] MAXIMO =  (1 <<< (XB - 1)) - 1;
localparam signed [AB-1:0] MINIMO = -(1 <<< (XB - 1));

genvar n;
generate for (n = 0; n < NM; n = n + 1) begin : saidas
	wire signed [AB-1:0] com_vies = $signed(acc[n*AB +: AB]) + $signed(vies[n*AB +: AB]);
	wire signed [AB-1:0] deslocado, ativado;

	if (DESLOCA_FIXO < 0) begin : desl_variavel
		wire [SB-1:0] desloca = cmd[2*KB+OB+SB-1:2*KB+OB];
		assign deslocado = com_vies >>> desloca;
	end else begin : desl_fixo
		assign deslocado = com_vies >>> DESLOCA_FIXO;
	end

	if (TEM_RELU != 0) begin : com_relu
		wire relu = cmd[2*KB+OB+DB];
		assign ativado = (relu && deslocado < 0) ? {AB{1'b0}} : deslocado;
	end else begin : sem_relu
		assign ativado = deslocado;
	end

	assign saturado[n*XB +: XB] = (ativado > MAXIMO) ? MAXIMO[XB-1:0] :
	                              (ativado < MINIMO) ? MINIMO[XB-1:0] : ativado[XB-1:0];
end endgenerate

always @ (posedge clk) begin
	y_valido <= rst ? 1'b0 : fim_soma & ultima;
	y_dado   <= saturado;
end

endmodule
