`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_ram2
// Description: Activation memory with two ports. Port A reads the sums'
//              inputs and, while the network loads, writes the inputs of the
//              network; port B writes the outputs of the layers. One block:
//              M10K has true dual port up to 512 x 20.
//              AREA_ONLY: the Cyclone V flow of Yosys has no true dual port;
//              for the area count, and only for it, the write of port A is
//              left out, and the two marks of port B come from a second
//              block (planes_marks) that is not counted. The logic is the
//              same.
// ======================================================================== //
module planes_ram2 #(
    parameter XB = 18,
    parameter AA = 9,
    parameter FILE = "ativacoes.hex"
)(
    input               clk,
    input      [AA-1:0] a_addr,
    input               a_we,
    input      [XB-1:0] a_din,
    output reg [XB-1:0] a_dout,
    input      [AA-1:0] b_addr,
    input               b_we,
    input      [XB-1:0] b_din,
    output reg [XB-1:0] b_dout
);
`ifdef SPLIT_MARKS
    // ECP5 has two ports of at most 18 bits: the marks go to a block of their own (timing runs only: no contents)
    (* ram_style = "block", no_rw_check *) reg [XB-3:0] mem [0:(1<<AA)-1];
    (* ram_style = "block", no_rw_check *) reg    [1:0] mrk [0:(1<<AA)-1];
    always @(posedge clk) begin
        if (a_we) mem[a_addr] <= a_din[XB-3:0];
        else      a_dout[XB-3:0] <= mem[a_addr];
    end
    always @(posedge clk) begin
        if (b_we) mem[b_addr] <= b_din[XB-3:0];
        else      b_dout[XB-3:0] <= mem[b_addr];
    end
    always @(posedge clk) begin
        if (a_we) mrk[a_addr] <= a_din[XB-1:XB-2];
        else      a_dout[XB-1:XB-2] <= mrk[a_addr];
    end
    always @(posedge clk) begin
        if (b_we) mrk[b_addr] <= b_din[XB-1:XB-2];
        else      b_dout[XB-1:XB-2] <= mrk[b_addr];
    end
`else
    (* ramstyle = "M10K, no_rw_check", ram_style = "block", syn_ramstyle = "block_ram" *) reg [XB-1:0] mem [0:(1<<AA)-1];

    initial $readmemh(FILE, mem);

    always @(posedge clk) begin
`ifndef AREA_ONLY
        if (a_we) mem[a_addr] <= a_din;
        else
`endif
        a_dout <= mem[a_addr];
    end

`ifdef AREA_ONLY
    always @(posedge clk) if (b_we) mem[b_addr] <= b_din;
    planes_marks u_marks (.clk(clk), .addr(b_addr[0]), .mb(b_dout[XB-1]), .mr(b_dout[XB-2]));
`else
    always @(posedge clk) begin
        if (b_we) mem[b_addr] <= b_din;
        else      b_dout <= mem[b_addr];
    end
`endif
`endif

endmodule

`ifdef AREA_ONLY
(* blackbox *) module planes_marks (input clk, input addr, output mb, output mr); endmodule
`endif
