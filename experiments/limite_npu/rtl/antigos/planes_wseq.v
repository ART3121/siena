`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: planes_wseq
// Description: The sequencer of the bit-plane NPU, third version: one state
//              per window (s) instead of layer and position, and every
//              counter an LFSR that starts from a constant (a synchronous
//              clear, no logic) and ends at a value that depends on s.
//                s    window: the positions of a conv1D, one after the
//                     other, or a whole dense layer
//                pr   row of the weight memory; ps, the slice, takes one
//                     step each time pr goes around
//                rp   activation read, and the address of the inputs in LOAD
//                     (the memory has two ports). Back to base at the end of
//                     each plane
//                nb   start of the next window, captured from rp on the way
//                wp   activation write; walks over the padding words (skip)
//                k, p input and plane of the current sum
//              Comparisons use only the bits that matter (the ...M masks,
//              found and checked by the generator).
// ======================================================================== //
module planes_wseq #(
    parameter SB = 4,                   // bits of the window state
    parameter KB = 7,                   // bits of the input counter
    parameter PB = 5,                   // bits of the plane counter
    parameter DA = 11,                  // bits of a weight row
    parameter HB = 6,                   // bits of a weight slice
    parameter AA = 9,                   // bits of an activation address
    parameter FB = 2,                   // bits of the flush counter
    parameter HAS_SKIP = 1,             // some region has padding
    parameter HAS_BACK = 1,             // some layer has more than one position
    parameter [SB-1:0] TS = 0,          // feedback taps
    parameter [KB-1:0] TK = 0,
    parameter [PB-1:0] TP = 0,
    parameter [DA-1:0] TW = 0,
    parameter [HB-1:0] TH = 0,
    parameter [AA-1:0] TA = 0,
    parameter [SB-1:0] S0 = 0,          // first window, last window
    parameter [SB-1:0] SEND = 0,
    parameter [KB-1:0] K0 = 0,
    parameter [PB-1:0] P0 = 0,
    parameter [DA-1:0] PR0 = 0,
    parameter [DA-1:0] PRL = 0,         // last row: the slice changes after it
    parameter [HB-1:0] PS0 = 0,
    parameter [AA-1:0] R0 = 0,          // first word of the first window
    parameter [AA-1:0] A0 = 0,          // first input
    parameter [AA-1:0] W0 = 0,          // first word written
    parameter [AA-1:0] ILAST = 0,       // last input
    parameter [AA-1:0] ILASTM = 0,
    parameter [KB-1:0] KEM = 0,
    parameter [KB-1:0] KCM = 0,
    parameter [PB-1:0] NPM = 0,
    parameter [PB-1:0] FPM = 0,
    parameter [AA-1:0] WSM = 0,
    parameter [HB+DA-1:0] PEM = 0,
    parameter [FB-1:0]    FF = 0        // last lane of the other groups
)(
    input               clk,
    input               rst,
    input               x_valid,
    output              x_ready,
    output [HB+DA-1:0]  pw,
    output reg [AA-1:0] rp,
    output reg [AA-1:0] wp,
    output              run,
    output reg          first,
    output              isb,
    output              clip,
    output              wr,
    output     [FB-1:0] f_lane,
    output              clr,
    output              last_layer,
    output reg          done,
// Tables: functions of s, written by the generator
    output reg [SB-1:0] s,
    input      [KB-1:0] t_ke,           // k at the bias term
    input      [KB-1:0] t_kc,           // k when rp is at the next window
    input      [PB-1:0] t_np,           // last plane
    input      [PB-1:0] t_fp,           // last plane with inputs
    input   [HB+DA-1:0] t_pe,           // {ps, pr} at the end of the window
    input      [DA-1:0] t_prs,          // first weight of the layer
    input      [HB-1:0] t_pss,
    input      [AA-1:0] t_ws,           // where the layer writes
    input               t_lp,           // last position of the layer
    input               t_ll,           // last layer
    input      [FB-1:0] t_fl            // last lane of the last group
);
    localparam LOAD = 2'd0, RUN = 2'd1, FLUSH = 2'd2, STEP = 2'd3;

    reg  [1:0]    state;
    reg           full;                 // the inputs are in
    reg  [KB-1:0] k;
    reg  [PB-1:0] p;
    reg  [FB-1:0] f;
    reg           ex;
    reg  [DA-1:0] pr;
    reg  [HB-1:0] ps;
    reg  [AA-1:0] base;
    reg  [AA-1:0] nb;

// Auxiliar Wires
    wire          load     = (state == LOAD);
    wire          k_end    = ((k & KEM) == t_ke);
    wire          k_cap    = ((k & KCM) == t_kc);
    wire          ex_n     = ex | ((p & FPM) == t_fp);
    wire          p_end    = ((p & NPM) == t_np);
    wire          grp_end  = k_end & p_end;
    wire          pos_end  = ((pw & PEM) == t_pe);
    wire          last_pos = (HAS_BACK == 0) | t_lp;
    wire          f_end    = wr & (f == (pos_end ? t_fl : FF));
    wire          win_end  = f_end & pos_end;
    wire          net_end  = win_end & (s == SEND);
    wire          restart  = rst | net_end;
    wire          recv     = load & x_valid;
    wire          in_end   = recv & ((rp & ILASTM) == (ILAST & ILASTM));

    assign pw         = {ps, pr};
    assign run        = (state == RUN);
    assign x_ready    = load;
    assign isb        = k_end;
    assign last_layer = t_ll;
    assign clip       = (state == FLUSH) & (f == {FB{1'b1}});
    assign wr         = (state == FLUSH) & (FB == 2 ? (f == 0) : ~f[FB-1]);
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
        if (restart)     full <= 1'b0;
        else if (in_end) full <= 1'b1;
        if (restart)      s <= S0;
        else if (win_end) s <= {s[SB-2:0], ^(s & TS)};
        if (state != FLUSH) f <= -3;
        else                f <= f + 1'b1;
    end

// Planes and inputs
    always @(posedge clk) begin
        first <= ~run | k_end;
        if (!run)       ex <= 1'b0;
        else if (k_end) ex <= ex_n;
        if (!run)       p <= P0;
        else if (k_end) p <= {p[PB-2:0], ^(p & TP)};
        if (!run | (k_end & ~ex_n)) k <= K0;
        else if (!k_end)            k <= {k[KB-2:0], ^(k & TK)};
    end

// Weight pointer
    wire back = (HAS_BACK != 0) & win_end & ~last_pos;

    always @(posedge clk) begin
        if (restart) begin
            pr <= PR0;
            ps <= PS0;
        end else if (back) begin
            pr <= t_prs;
            ps <= t_pss;
        end else if (run) begin
            pr <= {pr[DA-2:0], ^(pr & TW)};
            if (pr == PRL) ps <= {ps[HB-2:0], ^(ps & TH)};
        end
    end

// Activation pointers
    always @(posedge clk) begin
        if (run & ~ex & k_cap) nb <= rp;
        if (restart)      base <= A0;
        else if (in_end)  base <= R0;
        else if (win_end) base <= nb;
        if (recv | (run & ~k_end)) rp <= {rp[AA-2:0], ^(rp & TA)};
        else if (!load)            rp <= base;
    end

    generate if (HAS_SKIP != 0) begin : g_skip
        reg  skip;
        wire there = ((wp & WSM) == t_ws);
        always @(posedge clk) begin
            skip <= ~restart & (skip ? ~there : (win_end & last_pos));
            if (restart) wp <= W0;
            else if (wr | (skip & ~there)) wp <= {wp[AA-2:0], ^(wp & TA)};
        end
    end else begin : g_noskip
        always @(posedge clk) begin
            if (restart) wp <= W0;
            else if (wr) wp <= {wp[AA-2:0], ^(wp & TA)};
        end
    end endgenerate

endmodule
