`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_fseq
// Description: The sequencer of the bit-plane NPU, fourth version: the loop
//              ends are not counted, they are marks stored in the memories.
//              Activation words carry two marks, in the bits M10K has left
//              (18 of 20 used), written back as they were read:
//                mb   next to last word of a block (the inputs a window moves
//                     by; the whole layer when it is dense)
//                mr   padding: the write pointer walks over it, and the last
//                     window of a conv1D is the one that ends in it
//              The weight stream carries one mark at the start of each plane
//              and two in the planes that only have the bias term:
//                inputs    [mark] x0 x1 ... bias    mark: last with inputs
//                bias only [mark] [mark2] bias      mark: last of the group
//                                                   mark2: last of the window
//              With WHOLE = 1 the weight is not in planes (planes_mac.v): a
//              group is one pass, [mark2] x0 x1 ... bias.
//              Pointers are LFSRs (XNOR, they start from zero).
//
//              Cycles of a plane with n inputs: 0 mark, 1..n inputs, n+1 bias.
//              The word read in cycle t is at the memory output in t+1, so
//              the mark of word n-2 is in kr at n+1.
// ======================================================================== //
module planes_fseq #(
    parameter YB = 3,                   // bits of the layer state
    parameter QB = 3,                   // bits of the block counter
    parameter DA = 11,                  // bits of a weight row
    parameter HB = 6,                   // bits of a weight slice
    parameter AA = 9,                   // bits of an activation address
    parameter FB = 2,                   // bits of the flush counter: 2 for one lane of planes, else log2(lanes) + 1, at least 3
    parameter WHOLE = 0,                // 1: whole weights, one pass per group
    parameter HAS_SKIP = 1,             // some region has padding
    parameter HAS_BACK = 1,             // some layer has more than one position
    parameter [YB-1:0] TY = 0,          // feedback taps
    parameter [DA-1:0] TW = 0,
    parameter [HB-1:0] TH = 0,
    parameter [AA-1:0] TA = 0,
    parameter [DA-1:0] PR0 = 0,
    parameter [DA-1:0] PRL = 0,         // last row: the slice changes after it
    parameter [HB-1:0] PS0 = 0,
    parameter [AA-1:0] A0 = 0,          // first input (the first window starts at 0)
    parameter [AA-1:0] W0 = 0,          // first word written
    parameter [AA-1:0] ILAST = 0,       // last input
    parameter [AA-1:0] ILASTM = 0,
    parameter [FB-1:0] FF = 0           // f at the last lane
)(
    input               clk,
    input               rst,
    input               x_valid,
    output              x_ready,
    output [HB+DA-1:0]  pw,
    input               w0,             // first bit of the weight word, two cycles after pw
    output reg [AA-1:0] rp,
    input               a_mb,
    input               a_mr,
    output reg [AA-1:0] wp,
    input               b_mr,
    output              en,             // a product in this cycle
    output              sh,             // the first of its plane
    output              isb,            // the bias term
    output              clip,
    output              wr,
    output     [FB-1:0] f_lane,
    output              clr,
    output              last_layer,
    output reg          done,
// Tables: functions of y, written by the generator
    output reg [YB-1:0] y,
    input      [QB-1:0] t_q,            // blocks of a window
    input      [DA-1:0] t_prs,          // first weight of the layer
    input      [HB-1:0] t_pss,
    input               t_ll,           // last layer
    input      [FB-1:0] t_fl            // f at the last lane of the last group
);
    localparam LANES = (FB > 2);        // more than one write: rp walks ahead of wp and reads the marks to write back
    localparam LOAD = 2'd0, RUN = 2'd1, FLUSH = 2'd2, STEP = 2'd3;

    reg  [1:0]    state;
    reg           full, ph;
    reg           slot, sl1, sl2, sl3;
    reg           ex, c, we, lp;
    reg           kr, b1r, mrr;
    reg  [QB-1:0] q;
    reg  [FB-1:0] f;
    reg  [DA-1:0] pr;
    reg  [HB-1:0] ps;
    reg  [AA-1:0] base;
    reg  [AA-1:0] nb;

// Auxiliar Wires
    wire load     = (state == LOAD);
    wire run      = (state == RUN);
    wire bs       = ex ? sl2 : kr;
    wire grp_end  = (WHOLE != 0) ? kr : ex & sl2 & w0;
    wire f_end    = wr & (f == (we ? t_fl : FF));
    wire win_end  = f_end & we;
    wire last_pos = (HAS_BACK == 0) | lp;
    wire net_end  = win_end & last_layer;
    wire restart  = rst | net_end;
    wire recv     = ph & x_valid;
    wire in_end   = recv & ((rp & ILASTM) == (ILAST & ILASTM));
    wire mark     = a_mb & run & ~slot & ~ex;

    assign pw         = {ps, pr};
    assign x_ready    = ph;
    assign en         = run & ~slot & ~(ex & sl1);
    assign sh         = ex ? sl2 : sl1;
    assign isb        = bs;
    assign last_layer = t_ll;
    assign clip       = (state == FLUSH) & (f == {FB{1'b1}});
    assign wr         = (state == FLUSH) & ~f[FB-1] & (FB > 2 | ~f[0]);
    assign f_lane     = f;
    assign clr        = f_end | load;

// State
    always @(posedge clk) begin
        done <= net_end & ~rst;
        if (rst) state <= STEP;
        else case (state)
            LOAD:  if (in_end) state <= STEP;
            RUN:   if (grp_end) state <= FLUSH;
            FLUSH: if (f_end) state <= STEP;
            STEP:  state <= full ? RUN : LOAD;
        endcase
        ph <= load & ~recv & ~rst;
        if (restart)     full <= 1'b0;
        else if (in_end) full <= 1'b1;
        if (restart)                 y <= {YB{1'b0}};
        else if (win_end & last_pos) y <= {y[YB-2:0], ~^(y & TY)};
        if (state != FLUSH) f <= (WHOLE != 0) ? -4 : -3;
        else                f <= f + 1'b1;
    end

// Planes
    always @(posedge clk) begin
        slot <= (state == STEP) | (run & bs & ~grp_end);
        sl1  <= slot;
        sl2  <= sl1 & run;
        sl3  <= sl2;
        if (!run)    ex <= 1'b0;
        else if (kr) ex <= (WHOLE == 0) & c;
        if (sl2) c  <= w0;
        if ((WHOLE != 0) ? sl2 : sl3) we <= w0;
    end

// Blocks of the window
    always @(posedge clk) begin
        if (slot)      q <= {QB{1'b0}};
        else if (a_mb) q <= q + 1'b1;
        kr  <= mark & (q == t_q);
        b1r <= mark & (q == 0);
        mrr <= a_mr;
        if (kr) lp <= b1r | mrr;
    end

// Weight pointer
    wire back = win_end & ~last_pos;

    always @(posedge clk) begin
        if (restart) begin
            pr <= PR0;
            ps <= PS0;
        end else if (back) begin
            pr <= t_prs;
            ps <= t_pss;
        end else if (run) begin
            pr <= {pr[DA-2:0], ~^(pr & TW)};
            if (pr == PRL) ps <= {ps[HB-2:0], ~^(ps & TH)};
        end
    end

// Activation pointers
    always @(posedge clk) begin
        if (b1r | (kr & mrr)) nb <= rp;
        if (restart)      base <= A0;
        else if (in_end)  base <= {AA{1'b0}};
        else if (win_end) base <= nb;
        if (recv | (run & ~slot & ~ex & ~kr) | (LANES & (clip | wr))) rp <= {rp[AA-2:0], ~^(rp & TA)};
        else if (!load) rp <= (LANES & (state == FLUSH)) ? wp : base;
    end

    generate if (HAS_SKIP != 0) begin : g_skip
        reg  mv;
        wire go = wr | (b_mr & ~mv);
        always @(posedge clk) begin
            mv <= go | restart;
            if (restart) wp <= W0;
            else if (go) wp <= {wp[AA-2:0], ~^(wp & TA)};
        end
    end else begin : g_noskip
        always @(posedge clk) begin
            if (restart) wp <= W0;
            else if (wr) wp <= {wp[AA-2:0], ~^(wp & TA)};
        end
    end endgenerate

endmodule
