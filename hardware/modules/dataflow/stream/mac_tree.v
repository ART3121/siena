`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: mac_tree
// Author:      Arthur Araújo Martins
// Date:        2026-12-07
//
// Description: Multiply-accumulate of NP products per cycle, pipelined for
//              a fast clock: the NP products are registered, then added in
//              pairs, one register per level of the tree (L = clog2(NP)
//              levels), then accumulated. x and w enter together; their sum
//              reaches the accumulator L + 1 cycles later, and en and first
//              must come aligned with it:
//                en and first  acc <= sum (a new sum)
//                en alone      acc <= acc + sum
//              acc shows the result the cycle after. x[p] is in
//              x[p*XB +: XB] and w[p] in w[p*WB +: WB]. A partial sum may
//              wrap around in AB bits; when the whole sum fits, the result is
//              right all the same (two's complement).
// ======================================================================== //
module mac_tree #(
    parameter NP = 1,                   // products per cycle
    parameter XB = 16,                  // input bits
    parameter WB = 16,                  // weight bits
    parameter AB = 40                   // accumulator bits
)(
    input                      clk,
    input          [NP*XB-1:0] x,
    input          [NP*WB-1:0] w,
    input                      en,
    input                      first,
    output reg signed [AB-1:0] acc
);

    localparam L = (NP > 1) ? $clog2(NP) : 0;

    // terms at level l (level 0: the products), and where level l starts in tree
    function integer size;
        input integer l;
        size = (NP + (1 << l) - 1) >> l;
    endfunction

    function integer start;
        input integer l;
        integer i;
        begin
            start = 0;
            for (i = 0; i < l; i = i + 1)
                start = start + size(i);
        end
    endfunction

    localparam NT = start(L + 1);

    reg            [NT*AB-1:0] tree;
    reg signed        [XB-1:0] xp;
    reg signed        [WB-1:0] wp;
    reg signed     [XB+WB-1:0] prod;
    wire signed       [AB-1:0] sum = tree[start(L)*AB +: AB];

    integer p, l, i;
    always @(posedge clk) begin
        for (p = 0; p < NP; p = p + 1) begin
            xp   = x[p*XB +: XB];
            wp   = w[p*WB +: WB];
            prod = wp * xp;
            tree[p*AB +: AB] <= {{(AB-XB-WB){prod[XB+WB-1]}}, prod};
        end
        for (l = 1; l <= L; l = l + 1)
            for (i = 0; i < size(l); i = i + 1)
                if (2 * i + 1 < size(l - 1))
                    tree[(start(l)+i)*AB +: AB] <= tree[(start(l-1)+2*i)*AB +: AB]
                                                 + tree[(start(l-1)+2*i+1)*AB +: AB];
                else
                    tree[(start(l)+i)*AB +: AB] <= tree[(start(l-1)+2*i)*AB +: AB];
    end

    always @(posedge clk) begin
        if      (en & first) acc <= sum;
        else if (en)         acc <= acc + sum;
    end

endmodule
