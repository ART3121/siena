`timescale 1 ns / 1 ps

module alkaid_jet_mlp_b_wrapper (
    input clk,
    // verilator lint_off UNUSEDSIGNAL,
    input wire [127:0] model_inp,
    // verilator lint_on UNUSEDSIGNAL,
    output wire [49:0] model_out
);

wire [127:0] model_inp_packed;
    wire [49:0] model_out_packed;

    assign model_inp_packed[127:0] = model_inp[127:0];
    assign model_out[49:0] = model_out_packed[49:0];

    alkaid_jet_mlp_b alkaid_jet_mlp_b_inst (
        .clk(clk),
        .model_inp(model_inp_packed),
        .model_out(model_out_packed)
    );

endmodule
