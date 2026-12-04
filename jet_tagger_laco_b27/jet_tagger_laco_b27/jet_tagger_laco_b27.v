module jet_tagger_laco_b27 (

input  clk, rst,
input  signed [26:0] in ,
output signed [26:0] out,
output [0:0] req_in,
output [0:0] out_en);

/* verilator tracing_off */

wire itr = 1'b0;
wire cheguei;
wire [0:0] lk_toma, lk_cade, lk_valeu, lk_taqui;
wire [26:0] lk_cade_dado;
wire [26:0] lk_toma_dado;
assign lk_valeu[0] = 1'b0;
assign lk_taqui[0] = 1'b0;
assign lk_cade_dado[26:0] = 0;
wire proc_req_in, proc_out_en;
wire [0:0] addr_in;
wire [0:0] addr_out;

`ifdef __ICARUS__
 `ifndef YANC_SIM_VIS
  `define YANC_SIM_VIS
 `endif
`endif
`ifdef YANC_TRACE
 `ifndef YANC_SIM_VIS
  `define YANC_SIM_VIS
 `endif
`endif

`ifdef YANC_SIM_VIS
wire mem_wr;
wire [12:0] mem_addr_wr;
wire [7:0] pc_sim_val;
`endif

processor#(.NUBITS(27),
.NBMANT(23),
.NBEXPO(8),
.NBOPER(13),
.NUGAIN(128),
.MDATAS(4548),
.MINSTS(180),
.SDEPTH(2),
.DDEPTH(2),
.NBIOIN(1),
.NBIOOU(1),
.FFTSIZ(3),
.FROUND(0),
.LOD(1),
.SET(1),
.P_INN(1),
.STI(1),
.ADD(1),
.LES(1),
.JIZ(1),
.LDI(1),
.P_LOD(1),
.S_MLT(1),
.SRS(1),
.PST(1),
.GRE(1),
.NEG_M(1),
.OUT(1),
.DFILE("jet_tagger_laco_b27_data.mif"),
.IFILE("jet_tagger_laco_b27_inst.mif"))

`ifdef YANC_SIM_VIS
p_jet_tagger_laco_b27 (clk, rst, in, out, addr_in, addr_out, proc_req_in, proc_out_en, itr, cheguei, lk_toma, lk_cade, lk_valeu, lk_taqui, lk_cade_dado, lk_toma_dado, mem_wr, mem_addr_wr,pc_sim_val);
`else
p_jet_tagger_laco_b27 (clk, rst, in, out, addr_in, addr_out, proc_req_in, proc_out_en, itr, cheguei, lk_toma, lk_cade, lk_valeu, lk_taqui, lk_cade_dado, lk_toma_dado);
`endif

assign req_in = proc_req_in;
assign out_en = proc_out_en;

/* verilator tracing_on */

// ----------------------------------------------------------------------------
// Simulation -----------------------------------------------------------------
// ----------------------------------------------------------------------------

`ifdef YANC_SIM_VIS

// I/O ------------------------------------------------------------------------

reg signed [26:0] in_sim_0 = 0;
reg req_in_sim_0 = 0;

reg signed [26:0] out_sig_0 = 0;
reg out_en_sim_0 = 0;

always @ (posedge clk) begin
   if (req_in[0]) in_sim_0 <= in;
end
always @ (*) begin
   req_in_sim_0 = req_in[0];
end

always @ (posedge clk) begin
   if (out_en[0]) out_sig_0 <= out;
end
always @ (*) begin
   out_en_sim_0 = out_en[0];
end

// variables ------------------------------------------------------------------

reg [26:0] me1_f_main_v_j_e_ = 0;
reg [26:0] me1_f_main_v_p_e_ = 0;
reg [26:0] me1_f_main_v_acc_e_ = 0;
reg [26:0] me1_f_main_v_k_e_ = 0;

always @ (posedge clk) begin
   if (mem_addr_wr == 4534 && mem_wr) me1_f_main_v_j_e_ <= out;
   if (mem_addr_wr == 4537 && mem_wr) me1_f_main_v_p_e_ <= out;
   if (mem_addr_wr == 4538 && mem_wr) me1_f_main_v_acc_e_ <= out;
   if (mem_addr_wr == 4539 && mem_wr) me1_f_main_v_k_e_ <= out;
end

// instructions ---------------------------------------------------------------

reg [26:0] valr2=0;
/* verilator tracing_off */
reg [26:0] valr1 /* verilator public_flat */=0;
reg [26:0] valr3 /* verilator public_flat */=0;
reg [26:0] valr4 /* verilator public_flat */=0;
reg [26:0] valr5 /* verilator public_flat */=0;
reg [26:0] valr6 /* verilator public_flat */=0;
reg [26:0] valr7 /* verilator public_flat */=0;
reg [26:0] valr8 /* verilator public_flat */=0;
reg [26:0] valr9 /* verilator public_flat */=0;
reg [26:0] valr10 /* verilator public_flat */=0;
/* verilator tracing_on */

reg [19:0] min [0:180-1];

/* verilator tracing_off */ reg signed [19:0] linetab /* verilator public_flat */ =-1; /* verilator tracing_on */
reg signed [19:0] linetabs=-1;

initial	$readmemb("pc_jet_tagger_laco_b27_mem.txt",min);

always @ (posedge clk) begin
if (pc_sim_val < 180) linetab <= min[pc_sim_val];
linetabs <= linetab;   
valr1    <= {{(19){1'b0}}, pc_sim_val};
valr2    <= valr1;
valr3    <= valr2;
valr4    <= valr3;
valr5    <= valr4;
valr6    <= valr5;
valr7    <= valr6;
valr8    <= valr7;
valr9    <= valr8;
valr10   <= valr9;
end

`endif

endmodule