`timescale 1 ns / 1 ps

module alkaid_jet_tagger (
    input clk,
    input wire [127:0] model_inp,
    output reg [54:0] model_out
);

    wire [127:0] INTERNAL_logic0_inp;
    wire [5661:0] INTERNAL_logic0_outp;
    wire [3136:0] INTERNAL_logic10_inp;
    wire [643:0] INTERNAL_logic10_outp;
    wire [643:0] INTERNAL_logic11_inp;
    wire [1412:0] INTERNAL_logic11_outp;
    wire [1412:0] INTERNAL_logic12_inp;
    wire [582:0] INTERNAL_logic12_outp;
    wire [582:0] INTERNAL_logic13_inp;
    wire [54:0] INTERNAL_logic13_outp;
    wire [5661:0] INTERNAL_logic1_inp;
    wire [2593:0] INTERNAL_logic1_outp;
    wire [2593:0] INTERNAL_logic2_inp;
    wire [2808:0] INTERNAL_logic2_outp;
    wire [2808:0] INTERNAL_logic3_inp;
    wire [6357:0] INTERNAL_logic3_outp;
    wire [6357:0] INTERNAL_logic4_inp;
    wire [10568:0] INTERNAL_logic4_outp;
    wire [10568:0] INTERNAL_logic5_inp;
    wire [7898:0] INTERNAL_logic5_outp;
    wire [7898:0] INTERNAL_logic6_inp;
    wire [3063:0] INTERNAL_logic6_outp;
    wire [3063:0] INTERNAL_logic7_inp;
    wire [900:0] INTERNAL_logic7_outp;
    wire [900:0] INTERNAL_logic8_inp;
    wire [8728:0] INTERNAL_logic8_outp;
    wire [8728:0] INTERNAL_logic9_inp;
    wire [3136:0] INTERNAL_logic9_outp;
    reg [127:0] model_inp_reg;
    reg [3136:0] stage10_inp;
    reg [643:0] stage11_inp;
    reg [1412:0] stage12_inp;
    reg [582:0] stage13_inp;
    reg [5661:0] stage1_inp;
    reg [2593:0] stage2_inp;
    reg [2808:0] stage3_inp;
    reg [6357:0] stage4_inp;
    reg [10568:0] stage5_inp;
    reg [7898:0] stage6_inp;
    reg [3063:0] stage7_inp;
    reg [900:0] stage8_inp;
    reg [8728:0] stage9_inp;
    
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
    logic11 _inst_logic11 (.model_inp(INTERNAL_logic11_inp), .model_out(INTERNAL_logic11_outp));
    logic12 _inst_logic12 (.model_inp(INTERNAL_logic12_inp), .model_out(INTERNAL_logic12_outp));
    logic13 _inst_logic13 (.model_inp(INTERNAL_logic13_inp), .model_out(INTERNAL_logic13_outp));
    
    assign INTERNAL_logic0_inp[127:0] = model_inp_reg[127:0];
    assign INTERNAL_logic1_inp[5661:0] = stage1_inp[5661:0];
    assign INTERNAL_logic2_inp[2593:0] = stage2_inp[2593:0];
    assign INTERNAL_logic3_inp[2808:0] = stage3_inp[2808:0];
    assign INTERNAL_logic4_inp[6357:0] = stage4_inp[6357:0];
    assign INTERNAL_logic5_inp[10568:0] = stage5_inp[10568:0];
    assign INTERNAL_logic6_inp[7898:0] = stage6_inp[7898:0];
    assign INTERNAL_logic7_inp[3063:0] = stage7_inp[3063:0];
    assign INTERNAL_logic8_inp[900:0] = stage8_inp[900:0];
    assign INTERNAL_logic9_inp[8728:0] = stage9_inp[8728:0];
    assign INTERNAL_logic10_inp[3136:0] = stage10_inp[3136:0];
    assign INTERNAL_logic11_inp[643:0] = stage11_inp[643:0];
    assign INTERNAL_logic12_inp[1412:0] = stage12_inp[1412:0];
    assign INTERNAL_logic13_inp[582:0] = stage13_inp[582:0];

    always @(posedge clk) begin
            model_inp_reg[127:0] <= model_inp[127:0];
        stage1_inp[5661:0] <= INTERNAL_logic0_outp[5661:0];
        stage2_inp[2593:0] <= INTERNAL_logic1_outp[2593:0];
        stage3_inp[2808:0] <= INTERNAL_logic2_outp[2808:0];
        stage4_inp[6357:0] <= INTERNAL_logic3_outp[6357:0];
        stage5_inp[10568:0] <= INTERNAL_logic4_outp[10568:0];
        stage6_inp[7898:0] <= INTERNAL_logic5_outp[7898:0];
        stage7_inp[3063:0] <= INTERNAL_logic6_outp[3063:0];
        stage8_inp[900:0] <= INTERNAL_logic7_outp[900:0];
        stage9_inp[8728:0] <= INTERNAL_logic8_outp[8728:0];
        stage10_inp[3136:0] <= INTERNAL_logic9_outp[3136:0];
        stage11_inp[643:0] <= INTERNAL_logic10_outp[643:0];
        stage12_inp[1412:0] <= INTERNAL_logic11_outp[1412:0];
        stage13_inp[582:0] <= INTERNAL_logic12_outp[582:0];
        model_out[54:0] <= INTERNAL_logic13_outp[54:0];
        end

endmodule
