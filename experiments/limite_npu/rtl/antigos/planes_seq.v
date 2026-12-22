`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_seq
// Description: Sequencer of the bit-plane NPU. Loop nest, from the outside:
//              layer, position (conv1D), group of L outputs, bit plane of
//              the weights (least significant first), input k. One weight
//              bit per lane and one activation per cycle.
//                LOAD  one network input per cycle into the activation
//                      memory
//                RUN   the planes of one group: each plane is the NI inputs
//                      of the window and one bias term; the E last planes
//                      have only the bias term, and are the extra right
//                      shift of the layer (no shifter exists)
//                FLUSH 3 cycles for the pipeline and the ReLU, then one
//                      write per lane (f counts from -3 to L - 1)
//                STEP  the counters take the values of the next group
//              No pointer has a base register: each is one register and one
//              adder, and the jumps are constants of the layer. pos_end
//              compares only the bits of pw that tell the end of a position
//              from the other group ends of the layer (PMASK, chosen by the
//              generator). Tables: entry i of a table of B-bit values is at
//              [i*B +: B].
// ======================================================================== //
module planes_seq #(
    parameter NL = 5,                   // layers
    parameter LB = 3,                   // bits of a layer index
    parameter KB = 7,                   // bits of the input counter
    parameter PB = 5,                   // bits of the plane counter
    parameter WA = 14,                  // bits of the weight pointer
    parameter AA = 9,                   // bits of an activation address
    parameter SB = 3,                   // bits of the position counter
    parameter FB = 2,                   // bits of the flush counter
    parameter [WA-1:0] PMASK = 0,
    parameter [AA-1:0] IMASK = 0,       // the bits of wp that tell the last input
    parameter [AA-1:0] ILAST = 0,       // wp at the last input
    parameter [AA-1:0] W0 = 0,          // wp and rp after reset
    parameter [AA-1:0] R0 = 0,
    parameter [AA-1:0] KIN = 0,         // step of wp at the last input
    parameter [NL*KB-1:0] NI = 0,       // inputs of a sum
    parameter [NL*PB-1:0] NP = 0,       // planes minus 1
    parameter [NL*PB-1:0] NE = 0,       // planes with only the bias
    parameter [NL*AA-1:0] RB = 0,       // step of rp: back to the window start
    parameter [NL*AA-1:0] RS = 0,       // step of rp: next position
    parameter [NL*AA-1:0] RJ = 0,       // step of rp: next layer
    parameter [NL*AA-1:0] WJ = 0,       // step of wp: next layer
    parameter [NL*WA-1:0] PE = 0,       // pw at the end of a position
    parameter [NL*WA-1:0] PS = 0,       // first weight word of the layer
    parameter [NL*SB-1:0] PO = 0,       // positions minus 1
    parameter [NL*FB-1:0] FL = 0,       // last lane of the last group
    parameter [FB-1:0]    FF = 0        // last lane of the other groups
)(
    input               clk,
    input               rst,
    input               x_valid,
    output              x_ready,
    output reg [WA-1:0] pw,
    output reg [AA-1:0] rp,
    output reg [AA-1:0] wp,
    output              load,
    output              run,
    output reg          first,          // first term of a plane
    output              isb,            // the bias term
    output              clip,           // the sums are ready: ReLU
    output              wr,             // a lane is written
    output     [FB-1:0] f_lane,         // which one
    output              clr,            // clear the sums
    output              last_layer,
    output reg          done
);
    localparam LOAD = 2'd0, RUN = 2'd1, FLUSH = 2'd2, STEP = 2'd3;

    reg  [1:0]    state;
    reg  [LB-1:0] layer;
    reg  [SB-1:0] pos;
    reg  [KB-1:0] k;
    reg  [PB-1:0] p;
    reg  [FB-1:0] f;
    reg           ex;                   // a plane with only the bias

// Auxiliar Wires
    wire          k_end    = (k == {KB{1'b0}});
    wire          ex_n     = ex | (p == NE[layer*PB +: PB]);
    wire          grp_end  = k_end & (p == {PB{1'b0}});
    wire          pos_end  = ((pw & PMASK) == (PE[layer*WA +: WA] & PMASK));
    wire          last_pos = (pos == PO[layer*SB +: SB]);
    wire          f_end    = wr & (f == (pos_end ? FL[layer*FB +: FB] : FF));
    wire          lay_end  = f_end & pos_end & last_pos;
    wire          in_last  = ((wp & IMASK) == (ILAST & IMASK));
    wire          recv     = load & x_valid;

    assign load       = (state == LOAD);
    assign run        = (state == RUN);
    assign x_ready    = load;
    assign isb        = k_end;
    assign last_layer = (layer == NL - 1);
    assign clip       = (state == FLUSH) & (f == {FB{1'b1}});
    assign wr         = (state == FLUSH) & (FB == 2 ? (f == 0) : ~f[FB-1]);
    assign f_lane     = f;
    assign clr        = f_end | load;    // load: after a reset in the middle of a sample

// State
    always @(posedge clk) begin
        done <= lay_end & last_layer & ~rst;
        if (rst) begin
            state <= LOAD;
            layer <= {LB{1'b0}};
            pos   <= {SB{1'b0}};
        end else begin
            case (state)
                LOAD:  if (recv & in_last) state <= STEP;
                RUN:   if (grp_end) state <= FLUSH;
                FLUSH: if (f_end) state <= (lay_end & last_layer) ? LOAD : STEP;
                STEP:  state <= RUN;
            endcase
            if (f_end & pos_end) pos <= last_pos ? {SB{1'b0}} : pos + 1'b1;
            if (lay_end) layer <= last_layer ? {LB{1'b0}} : layer + 1'b1;
        end
        f <= (state == FLUSH) ? f + 1'b1 : -3;
    end

// Planes and inputs
    always @(posedge clk) begin
        first <= ~run | k_end;
        if (!run) begin
            k  <= NI[layer*KB +: KB];
            p  <= NP[layer*PB +: PB];
            ex <= 1'b0;
        end else if (k_end) begin
            k  <= ex_n ? {KB{1'b0}} : NI[layer*KB +: KB];
            p  <= p - 1'b1;
            ex <= ex_n;
        end else
            k  <= k - 1'b1;
    end

// Pointers
    wire          rp_en = (run & ~(k_end & ex)) | (f_end & pos_end);
    wire [AA-1:0] rp_d  = run ? (k_end ? RB[layer*AA +: AA] : {{(AA-1){1'b0}}, 1'b1})
                              : (last_pos ? RJ[layer*AA +: AA] : RS[layer*AA +: AA]);
    wire [AA-1:0] wp_d  = load ? (in_last ? KIN : {{(AA-1){1'b0}}, 1'b1})
                               : (lay_end ? WJ[layer*AA +: AA] : {{(AA-1){1'b0}}, 1'b1});

    always @(posedge clk) begin
        if (rst) begin
            pw <= {WA{1'b0}};
            rp <= R0;
            wp <= W0;
        end else begin
            if (run)
                pw <= pw + 1'b1;
            else if (f_end & pos_end & ~(last_pos & ~last_layer))
                pw <= last_layer ? {WA{1'b0}} : PS[layer*WA +: WA];
            if (rp_en)     rp <= rp + rp_d;
            if (recv | wr) wp <= wp + wp_d;
        end
    end

endmodule
