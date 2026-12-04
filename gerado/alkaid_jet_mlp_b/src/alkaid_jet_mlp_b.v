`timescale 1 ns / 1 ps

module alkaid_jet_mlp_b (
    input clk,
    input wire [127:0] model_inp,
    output reg [49:0] model_out
);

    wire [127:0] INTERNAL_logic0_inp;
    wire [3832:0] INTERNAL_logic0_outp;
    wire [627:0] INTERNAL_logic10_inp;
    wire [49:0] INTERNAL_logic10_outp;
    wire [3832:0] INTERNAL_logic1_inp;
    wire [1335:0] INTERNAL_logic1_outp;
    wire [1335:0] INTERNAL_logic2_inp;
    wire [1188:0] INTERNAL_logic2_outp;
    wire [1188:0] INTERNAL_logic3_inp;
    wire [1374:0] INTERNAL_logic3_outp;
    wire [1374:0] INTERNAL_logic4_inp;
    wire [2197:0] INTERNAL_logic4_outp;
    wire [2197:0] INTERNAL_logic5_inp;
    wire [2903:0] INTERNAL_logic5_outp;
    wire [2903:0] INTERNAL_logic6_inp;
    wire [1561:0] INTERNAL_logic6_outp;
    wire [1561:0] INTERNAL_logic7_inp;
    wire [631:0] INTERNAL_logic7_outp;
    wire [631:0] INTERNAL_logic8_inp;
    wire [581:0] INTERNAL_logic8_outp;
    wire [581:0] INTERNAL_logic9_inp;
    wire [627:0] INTERNAL_logic9_outp;
    reg [127:0] model_inp_reg;
    reg [627:0] stage10_inp;
    reg [3832:0] stage1_inp;
    reg [1335:0] stage2_inp;
    reg [1188:0] stage3_inp;
    reg [1374:0] stage4_inp;
    reg [2197:0] stage5_inp;
    reg [2903:0] stage6_inp;
    reg [1561:0] stage7_inp;
    reg [631:0] stage8_inp;
    reg [581:0] stage9_inp;
    
    logic0 _inst_logic0 (.model_inp(INTERNAL_logic0_inp), .model_out(INTERNAL_logic0_outp));
    logic1 _inst_logic1 (.model_inp(INTERNAL_logic1_inp), .model_out(INTERNAL_logic1_outp));
    logic2 _inst_logic2 (.model_inp(INTERNAL_logic2_inp), .model_out(INTERNAL_logic2_outp));
    logic3 _inst_logic3 (.model_inp(INTERNAL_logic3_inp), .model_out(INTERNAL_logic3_outp));
    logic4 _inst_logic4 (.model_inp(INTERNAL_logic4_inp), .model_out(INTERNAL_logic4_outp));
    logic5 _inst_logic5 (.model_inp(INTERNAL_logic5_inp), .model_out(INTERNAL_logic5_outp));
    logic6 _inst_logic6 (.model_inp(INTERNAL_logic6_inp), .model_out(INTERNAL_logic6_outp));
    logic7 _inst_logic7 (.model_inp(INTERNAL_logic7_inp), .model_out(INTERNAL_logic7_outp));
    logic8 _inst_logic8 (.model_inp(INTERNAL_logic8_inp), .model_out(INTERNAL_logic8_outp));
    logic9 _inst_logic9 (.model_inp(INTERNAL_logic9_inp), .model_out(INTERNAL_logic9_outp));
    logic10 _inst_logic10 (.model_inp(INTERNAL_logic10_inp), .model_out(INTERNAL_logic10_outp));
    
    assign INTERNAL_logic0_inp[127:0] = model_inp_reg[127:0];
    assign INTERNAL_logic1_inp[3832:0] = stage1_inp[3832:0];
    assign INTERNAL_logic2_inp[1335:0] = stage2_inp[1335:0];
    assign INTERNAL_logic3_inp[1188:0] = stage3_inp[1188:0];
    assign INTERNAL_logic4_inp[1374:0] = stage4_inp[1374:0];
    assign INTERNAL_logic5_inp[2197:0] = stage5_inp[2197:0];
    assign INTERNAL_logic6_inp[2903:0] = stage6_inp[2903:0];
    assign INTERNAL_logic7_inp[1561:0] = stage7_inp[1561:0];
    assign INTERNAL_logic8_inp[631:0] = stage8_inp[631:0];
    assign INTERNAL_logic9_inp[581:0] = stage9_inp[581:0];
    assign INTERNAL_logic10_inp[627:0] = stage10_inp[627:0];

    always @(posedge clk) begin
            model_inp_reg[127:0] <= model_inp[127:0];
        stage1_inp[3832:0] <= INTERNAL_logic0_outp[3832:0];
        stage2_inp[1335:0] <= INTERNAL_logic1_outp[1335:0];
        stage3_inp[1188:0] <= INTERNAL_logic2_outp[1188:0];
        stage4_inp[1374:0] <= INTERNAL_logic3_outp[1374:0];
        stage5_inp[2197:0] <= INTERNAL_logic4_outp[2197:0];
        stage6_inp[2903:0] <= INTERNAL_logic5_outp[2903:0];
        stage7_inp[1561:0] <= INTERNAL_logic6_outp[1561:0];
        stage8_inp[631:0] <= INTERNAL_logic7_outp[631:0];
        stage9_inp[581:0] <= INTERNAL_logic8_outp[581:0];
        stage10_inp[627:0] <= INTERNAL_logic9_outp[627:0];
        model_out[49:0] <= INTERNAL_logic10_outp[49:0];
        end

endmodule
