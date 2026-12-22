`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_lseq
// Description: The sequencer of the bit-plane NPU without address adders:
//              the same loops, states and outputs as planes_seq. Memory
//              contents can be in any order, so a pointer only has to visit
//              its words in a fixed order: the pointers and the input
//              counter are shift registers with one XOR (LFSRs), and the
//              generator places each word where the pointer will look.
//                pr   row of the weight memory, an LFSR; ps, the slice, goes
//                     up by one each time pr goes around
//                rp   activation read; back to the window start (base) at the
//                     end of each plane
//                nb   where the next window starts. Not computed: rp has
//                     already walked over it, and it is captured (at step
//                     KC of the window, or at its end in the last position:
//                     the regions of the layers follow each other)
//                wp   activation write. Words of padding are walked over
//                     (skip) until the first word of the next region
//                k    inputs left; every sum ends at the state KEND, and
//                     starts as far from it as the layer has inputs
//              A conv1D goes back to its first weight (PRS, PSS). The
//              generator chooses the start of pr so that the first rows of
//              the conv1D layers differ in as few bits as possible.
//              Comparisons use only the bits that matter (the ...M masks,
//              found by the generator).
// ======================================================================== //
module planes_lseq #(
    parameter NL = 5,                   // layers
    parameter LB = 3,                   // bits of a layer index
    parameter KB = 7,                   // bits of the input counter
    parameter PB = 5,                   // bits of the plane counter
    parameter DA = 11,                  // bits of a weight row
    parameter HB = 6,                   // bits of a weight slice
    parameter AA = 9,                   // bits of an activation address
    parameter SB = 3,                   // bits of the position counter
    parameter FB = 2,                   // bits of the flush counter
    parameter HAS_SKIP = 1,             // some region has padding
    parameter HAS_BACK = 1,             // some layer has more than one position
    parameter [DA-1:0] TW = 0,          // feedback taps
    parameter [AA-1:0] TA = 0,
    parameter [KB-1:0] TK = 0,
    parameter [DA-1:0] PR0 = 0,         // first row
    parameter [DA-1:0] PRL = 0,         // last row: the slice goes up after it
    parameter [AA-1:0] R0 = 0,          // first word of the first window
    parameter [AA-1:0] W0 = 0,          // first input
    parameter [AA-1:0] ILAST = 0,       // last input
    parameter [AA-1:0] ILASTM = 0,
    parameter [KB-1:0] KEND = 0,
    parameter [KB-1:0] KCM = 0,
    parameter [AA-1:0] WSM = 0,
    parameter [HB+DA-1:0] PEM = 0,
    parameter [NL*KB-1:0] KS = 0,       // k at the first input
    parameter [NL*KB-1:0] KC = 0,       // k when rp is at the next window
    parameter [NL*AA-1:0] WS = 0,       // first word written by the layer
    parameter [NL*PB-1:0] NP = 0,       // last plane
    parameter [NL*PB-1:0] FP = 0,       // last plane with inputs
    parameter [NL*(HB+DA)-1:0] PE = 0,  // {ps, pr} at the end of a position
    parameter [NL*DA-1:0] PRS = 0,      // first weight of the layer
    parameter [NL*HB-1:0] PSS = 0,
    parameter [NL*SB-1:0] PO = 0,       // positions minus 1
    parameter [NL*FB-1:0] FL = 0,       // last lane of the last group
    parameter [FB-1:0]    FF = 0        // last lane of the other groups
)(
    input               clk,
    input               rst,
    input               x_valid,
    output              x_ready,
    output [HB+DA-1:0]  pw,
    output reg [AA-1:0] rp,
    output reg [AA-1:0] wp,
    output              load,
    output              run,
    output reg          first,
    output              isb,
    output              clip,
    output              wr,
    output     [FB-1:0] f_lane,
    output              clr,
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
    reg           ex;
    reg  [DA-1:0] pr;
    reg  [HB-1:0] ps;
    reg  [AA-1:0] base;
    reg  [AA-1:0] nb;

// Auxiliar Wires
    wire [PB-1:0] np       = NP[layer*PB +: PB];
    wire [PB-1:0] fp       = FP[layer*PB +: PB];
    wire          k_end    = (k == KEND);
    // p goes up from 0: the first value with every 1 of np is np itself
    wire          ex_n     = ex | (&(p | ~fp));
    wire          grp_end  = k_end & (&(p | ~np));
    wire          pos_end  = ((pw & PEM) == (PE[layer*(HB+DA) +: HB+DA] & PEM));
    wire          last_pos = (HAS_BACK == 0) | (pos == PO[layer*SB +: SB]);
    wire          f_end    = wr & (f == (pos_end ? FL[layer*FB +: FB] : FF));
    wire          win_end  = f_end & pos_end;
    wire          lay_end  = win_end & last_pos;
    wire          net_end  = lay_end & last_layer;
    wire          in_last  = ((wp & ILASTM) == (ILAST & ILASTM));
    wire          recv     = load & x_valid;

    assign pw         = {ps, pr};
    assign load       = (state == LOAD);
    assign run        = (state == RUN);
    assign x_ready    = load;
    assign isb        = k_end;
    assign last_layer = (layer == NL - 1);
    assign clip       = (state == FLUSH) & (f == {FB{1'b1}});
    assign wr         = (state == FLUSH) & (FB == 2 ? (f == 0) : ~f[FB-1]);
    assign f_lane     = f;
    assign clr        = f_end | load;

// State
    always @(posedge clk) begin
        done <= net_end & ~rst;
        if (rst) begin
            state <= LOAD;
            layer <= {LB{1'b0}};
            pos   <= {SB{1'b0}};
        end else begin
            case (state)
                LOAD:  if (recv & in_last) state <= STEP;
                RUN:   if (grp_end) state <= FLUSH;
                FLUSH: if (f_end) state <= net_end ? LOAD : STEP;
                STEP:  state <= RUN;
            endcase
            if (win_end) pos <= last_pos ? {SB{1'b0}} : pos + 1'b1;
            if (lay_end) layer <= last_layer ? {LB{1'b0}} : layer + 1'b1;
        end
        f <= (state == FLUSH) ? f + 1'b1 : -3;
    end

// Planes and inputs
    always @(posedge clk) begin
        first <= ~run | k_end;
        if (!run) begin
            p  <= {PB{1'b0}};
            ex <= 1'b0;
        end else if (k_end) begin
            p  <= p + 1'b1;
            ex <= ex_n;
        end
        if (!run | (k_end & ~ex_n)) k <= KS[layer*KB +: KB];
        else if (!k_end)            k <= {k[KB-2:0], ^(k & TK)};
    end

// Weight pointer
    always @(posedge clk) begin
        if (rst | net_end) begin
            pr <= PR0;
            ps <= {HB{1'b0}};
        end else if (HAS_BACK != 0 && win_end && !last_pos) begin
            pr <= PRS[layer*DA +: DA];
            ps <= PSS[layer*HB +: HB];
        end else if (run) begin
            pr <= {pr[DA-2:0], ^(pr & TW)};
            if (pr == PRL) ps <= ps + 1'b1;
        end
    end

// Activation pointers
    wire cap = last_pos ? k_end : ((k & KCM) == (KC[layer*KB +: KB] & KCM));

    always @(posedge clk) begin
        if (run & ~ex & cap) nb <= rp;
        if (rst | net_end) base <= R0;
        else if (win_end)  base <= nb;
        rp <= (run & ~k_end) ? {rp[AA-2:0], ^(rp & TA)} : base;
    end

    generate if (HAS_SKIP != 0) begin : g_skip
        reg  skip;
        wire there = ((wp & WSM) == (WS[layer*AA +: AA] & WSM));
        always @(posedge clk) begin
            skip <= ~rst & (skip ? ~there : (recv & in_last) | (lay_end & ~last_layer));
            if (rst | net_end) wp <= W0;
            else if (recv | wr | (skip & ~there)) wp <= {wp[AA-2:0], ^(wp & TA)};
        end
    end else begin : g_noskip
        always @(posedge clk) begin
            if (rst | net_end) wp <= W0;
            else if (recv | wr) wp <= {wp[AA-2:0], ^(wp & TA)};
        end
    end endgenerate

endmodule
