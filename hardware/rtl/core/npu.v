`timescale 1ns / 1ps
// ======================================================================== //
// Module Name: npu
// Author:      Arthur Araújo Martins
// Date:        2026-12-04
//
// Description: An engine of dense and conv1D layers that runs whatever
//              network is loaded.
//
//              The network is not in the circuit. It is in three memories:
//              one command per layer, the weights and the biases. Written
//              through the load port, changing networks means writing other
//              words into them, with no new synthesis. The parameters set the
//              size of the largest network that fits and which blocks exist
//              (tools/compila_npu.py picks them for a set of networks and
//              documents the memory formats).
//
//              The arithmetic of each layer is that of tools/densa.py, with
//              every activation in XB bits:
//                acc = sum of w * x
//                out = sat(relu((acc + bias) >>> shift))
//
//              Use:
//                load    cfg_we with cfg_sel (0 command, 1 weight, 2 bias;
//                        with HAS_CONV, 3 the network's number of inputs
//                        minus 1), cfg_addr and cfg_data, one word per cycle,
//                        with the NPU idle (x_ready at 1). With NM MACs the
//                        address of a weight or a bias is word * NM + lane.
//                input   one activation per cycle on x_data, with x_valid,
//                        while x_ready is 1; after the network's last input
//                        the NPU starts by itself
//                output  the last layer's outputs, NM at a time on y_data
//                        (MAC m's in y_data[m*XB +: XB]), with y_valid at 1
//                        for one cycle per group; done is 1 for one cycle
//                        after the last group
//
//              Only what the networks use. The parameters that enable blocks:
//                HAS_RELU      the ReLU
//                FIXED_SHIFT   if not -1, the shifter is a wire and the
//                              command loses its field
//                HAS_CONV      conv1D: the dense computation repeated with
//                              the same weights over a window of the
//                              activations that moves `stride` per position
//                HAS_PAD       padding at the ends of the conv1D ("same"):
//                              the window moves over the sequence with zero
//                              activations before and after it, and whatever
//                              it reads outside the sequence enters the MAC
//                              as zero. The product by zero is still done:
//                              the computation takes the same cycles.
//                HAS_POS_BIAS  per-position conv1D bias: the bias memory
//                              holds the groups of each position in
//                              sequence, and its pointer does not return to
//                              the start at each position (the weights are
//                              still the same)
//                NM            MACs in parallel (a power of 2). Each one
//                              computes the sum of one output over the same
//                              activation: outputs leave in groups of NM, and
//                              the weight, bias and activation memories have
//                              NM lanes per word
//                SPARSE        skips zero weights (only with NM = 1 and no
//                              conv1D): the weight memory holds only the
//                              nonzero weights, each with the index of its
//                              activation and the output's last mark
//                CMD_FILE, WEIGHTS_FILE, BIAS_FILE, N_INPUTS
//                              the fixed network: the memories start with the
//                              contents of the .hex files and the load port
//                              is unused (tools/gera_dedicado.py)
//
//              The activations live in a two-half memory: each layer reads
//              one half and writes the other, and the halves swap roles at
//              every layer.
//
//              Inference time: the inputs, plus
//              (positions * inputs * groups + 4) cycles per layer, with
//              groups = outputs / NM (a dense layer has one position). With
//              SPARSE, (nonzero weights + 5) per layer, and every output
//              counts at least one. Within a layer, without SPARSE:
//                cycle t      the counters set the memory addresses
//                cycle t + 1  the NM weights and the activation leave the
//                             memories; the MACs accumulate
//                cycle t + 2  after the last term of a group: bias, shift,
//                             ReLU and saturation, and the NM outputs are
//                             written to the other half
//              SPARSE adds one cycle, because the activation's address comes
//              from the weight memory.
// ======================================================================== //
module npu #(
    parameter XB           = 14,        // activation bits
    parameter WB           = 16,        // weight bits
    parameter AB           = 40,        // accumulator bits
    parameter AMAX         = 64,        // largest number of activations between two layers
    parameter WMAX         = 8192,      // weight memory words
    parameter BMAX         = 256,       // bias memory words
    parameter LMAX         = 8,         // largest number of layers
    parameter SB           = 6,         // shift field bits
    parameter HAS_RELU     = 1,
    parameter HAS_CONV     = 0,
    parameter FIXED_SHIFT  = -1,
    parameter NM           = 1,
    parameter SPARSE       = 0,
    parameter HAS_PAD      = 0,
    parameter HAS_POS_BIAS = 0,
    parameter N_INPUTS     = 0,
    parameter CMD_FILE     = "",
    parameter WEIGHTS_FILE = "",
    parameter BIAS_FILE    = ""
)(
    input                    clk,
    input                    rst,
    input                    cfg_we,
    input             [ 1:0] cfg_sel,
    input             [23:0] cfg_addr,
    input           [AB-1:0] cfg_data,
    input                    x_valid,
    input    signed [XB-1:0] x_data,
    output                   x_ready,
    output reg               y_valid,
    output reg [NM*XB-1:0]   y_data,
    output reg               done
);

    localparam KB = $clog2(AMAX);
    localparam PB = $clog2(WMAX);
    localparam VB = $clog2(BMAX);
    localparam LB = $clog2(LMAX);
    localparam MB = $clog2(NM);                                         // bits that select the lane
    localparam GB = KB - MB;                                            // address bits of an activation word
    localparam PW = (SPARSE != 0) ? WB + KB + 1 : WB;                   // bits of one weight memory lane
    localparam DB = (FIXED_SHIFT < 0) ? SB : 0;                         // shift field bits in the command
    localparam RB = (HAS_RELU != 0) ? 1 : 0;                            // ReLU field bits
    localparam EB = (HAS_CONV != 0 && HAS_PAD != 0) ? 2*KB + 1 : 0;     // padding fields
    localparam UB = (HAS_CONV != 0 && HAS_POS_BIAS != 0) ? 1 : 0;       // per-position bias bit
    localparam OB = (HAS_CONV != 0) ? 2*KB + EB + UB : 0;               // conv1D fields: positions, stride and the two above
    localparam CB = 2*KB + OB + DB + RB + 1;                            // command bits
    localparam BB = (EB != 0) ? KB + 1 : KB;                            // window start bits: with padding it exceeds AMAX

    localparam LOAD = 2'd0, RUN = 2'd1, DRAIN = 2'd2;

// State
    reg    [1:0] state;
    reg [LB-1:0] layer;
    reg          half;                          // the activation half the layer reads
    reg [KB-1:0] k;                             // input of cycle t
    reg [KB-1:0] j;                             // output group of cycle t
    reg [PB-1:0] pp;                            // next weight word
    reg [VB-1:0] vp;                            // bias word of group j
    reg [KB-1:0] cnt;                           // inputs received so far
    reg    [1:0] drn;                           // cycles in DRAIN

    wire start = (state == LOAD) | (state == DRAIN && drn == 2'd3);    // a layer is about to start

// Load: the lane and the word of an address
    wire [NM-1:0] cfg_lane;
    wire   [23:0] cfg_word;

    generate
        if (NM > 1) begin : g_cfg_lanes
            assign cfg_lane = {{(NM-1){1'b0}}, 1'b1} << cfg_addr[MB-1:0];
            assign cfg_word = cfg_addr >> MB;
        end else begin : g_cfg_single
            assign cfg_lane = 1'b1;
            assign cfg_word = cfg_addr;
        end
    endgenerate

// Layer command
    wire [CB-1:0] cmd;
    wire [CB-1:0] cfg_cmd;

    // a command wider than the load port only exists with the fixed network in memory
    generate
        if (CB <= AB) begin : g_cmd_fits
            assign cfg_cmd = cfg_data[CB-1:0];
        end else begin : g_cmd_wide
            assign cfg_cmd = {{(CB-AB){1'b0}}, cfg_data};
        end
    endgenerate

    ram #(
        .WIDTH(CB),
        .DEPTH(LMAX),
        .INIT_FILE(CMD_FILE)
    ) u_commands (
        .clk(clk),
        .we(cfg_we && cfg_sel == 2'd0),
        .waddr(cfg_addr[LB-1:0]),
        .wdata(cfg_cmd),
        .raddr(layer),
        .rdata(cmd)
    );

    wire [KB-1:0] ni_m1      = cmd[KB-1:0];         // inputs of one sum, minus 1
    wire [KB-1:0] ng_m1      = cmd[2*KB-1:KB];      // groups of NM outputs, minus 1
    wire          last_layer = cmd[CB-1];

    wire last_k  = (k == ni_m1);
    wire last_j  = (j == ng_m1);
    wire pos_end = (state == RUN) & last_k & last_j;    // last product of a position

// conv1D: the moving window
    wire          last_pos;                     // the current position is the layer's last
    wire [KB-1:0] window;                       // where the window starts in the activations
    wire [KB-1:0] inputs_m1;                    // network inputs, minus 1
    wire [PB-1:0] pp_first;                     // the layer's first weight word
    wire [VB-1:0] vp_first;                     // the layer's first bias word
    wire          zero_x;                       // the activation read fell in the padding: it enters as zero

    generate
        if (HAS_CONV != 0) begin : g_conv
            wire [KB-1:0] np_m1  = cmd[3*KB-1:2*KB];
            wire [KB-1:0] stride = cmd[4*KB-1:3*KB];
            reg  [KB-1:0] pos;
            reg  [BB-1:0] base;                 // where the window starts, counting the padding
            reg  [PB-1:0] pp0;
            reg  [VB-1:0] vp0;

            always @(posedge clk) begin
                if (start) begin
                    pos  <= {KB{1'b0}};
                    base <= {BB{1'b0}};
                    pp0  <= pp;
                    vp0  <= vp;
                end else if (pos_end) begin
                    pos  <= pos + 1'b1;
                    base <= base + stride;
                end
            end

            assign last_pos = (pos == np_m1);
            assign pp_first = pp0;
            assign vp_first = vp0;

            if (HAS_PAD != 0) begin : g_pad
                wire [KB-1:0] pad_pre = cmd[5*KB-1:4*KB];   // zero activations before the sequence
                wire   [KB:0] pad_end = cmd[6*KB:5*KB];     // the padding plus the sequence's activations
                wire   [KB:0] idx     = base + k;           // this cycle's activation, counting the padding
                reg           out1;

                // window + k gives idx - pad_pre, the memory index (valid only inside the sequence)
                assign window = base[KB-1:0] - pad_pre;

                // one cycle later, together with the activation the memory delivers
                always @(posedge clk) out1 <= (idx < {1'b0, pad_pre}) | (idx >= pad_end);
                assign zero_x = out1;
            end else begin : g_no_pad
                assign window = base;
                assign zero_x = 1'b0;
            end

            // the network's number of inputs: fixed or loaded
            if (N_INPUTS != 0) begin : g_inputs_fixed
                assign inputs_m1 = N_INPUTS - 1;
            end else begin : g_inputs_loaded
                reg [KB-1:0] n_in;
                always @(posedge clk)
                    if (cfg_we && cfg_sel == 2'd3) n_in <= cfg_data[KB-1:0];
                assign inputs_m1 = n_in;
            end
        end else begin : g_no_conv
            assign last_pos  = 1'b1;
            assign window    = {KB{1'b0}};
            assign inputs_m1 = (N_INPUTS != 0) ? N_INPUTS - 1 : ni_m1;
            assign pp_first  = {PB{1'b0}};
            assign vp_first  = {VB{1'b0}};
            assign zero_x    = 1'b0;
        end
    endgenerate

    wire rewind = pos_end & ~last_pos;          // another position: the same weights again
    wire rewind_vp;                             // and the same biases, unless the layer has one per position

    generate
        if (UB != 0) begin : g_pos_bias
            assign rewind_vp = rewind & ~cmd[4*KB+EB];
        end else begin : g_no_pos_bias
            assign rewind_vp = rewind;
        end
    endgenerate

    wire stop;                                  // SPARSE: the layer's last weight word went by

// Sequencer
    assign x_ready = (state == LOAD);
    wire   recv    = x_valid & x_ready;

    always @(posedge clk) begin
        done <= 1'b0;
        if (rst) begin
            state <= LOAD;
            layer <= {LB{1'b0}};
            half  <= 1'b0;
            cnt   <= {KB{1'b0}};
            pp    <= {PB{1'b0}};
            vp    <= {VB{1'b0}};
        end else case (state)
            LOAD: if (recv) begin
                cnt <= cnt + 1'b1;
                if (cnt == inputs_m1) begin
                    state <= RUN;
                    k     <= {KB{1'b0}};
                    j     <= {KB{1'b0}};
                end
            end
            RUN: if (SPARSE != 0) begin
                // the weight words go by in a row; the mark in them says where the layer ends
                if (stop) begin
                    state <= DRAIN;
                    drn   <= 2'd0;
                end else
                    pp <= pp + 1'b1;
            end else begin
                pp <= rewind ? pp_first : pp + 1'b1;
                k  <= last_k ? {KB{1'b0}} : k + 1'b1;
                if (last_k) begin
                    vp <= rewind_vp ? vp_first : vp + 1'b1;
                    j  <= last_j ? {KB{1'b0}} : j + 1'b1;
                    if (last_j & last_pos) begin
                        state <= DRAIN;
                        drn   <= 2'd0;
                    end
                end
            end
            // wait for the last stages and for the next command to leave the memory
            DRAIN: begin
                drn <= drn + 1'b1;
                if (drn == 2'd2) begin
                    done <= last_layer;
                    if (last_layer) begin
                        layer <= {LB{1'b0}};
                        half  <= 1'b0;
                        cnt   <= {KB{1'b0}};
                        pp    <= {PB{1'b0}};
                        vp    <= {VB{1'b0}};
                    end else begin
                        layer <= layer + 1'b1;
                        half  <= ~half;
                    end
                end
                if (drn == 2'd3) begin
                    state <= last_layer ? LOAD : RUN;
                    k     <= {KB{1'b0}};
                    j     <= {KB{1'b0}};
                end
            end
            default: state <= LOAD;
        endcase
    end

// Weight, bias and activation memories
    wire [NM*PW-1:0] w;                         // weight word
    wire [NM*AB-1:0] bias;                      // bias word
    wire [NM*XB-1:0] act;                       // activation word
    wire    [XB-1:0] a;                         // the activation picked from it
    wire    [KB-1:0] rd;                        // index of the activation to read
    wire    [VB-1:0] bias_addr;
    wire             sum_done;                  // the accumulators hold the whole sums of a group
    wire [NM*XB-1:0] sat;                       // the group's outputs
    reg     [GB-1:0] wr;                        // word where the next output group is written

    ram #(
        .WIDTH(PW),
        .LANES(NM),
        .DEPTH(WMAX),
        .INIT_FILE(WEIGHTS_FILE)
    ) u_weights (
        .clk(clk),
        .we({NM{cfg_we && cfg_sel == 2'd1}} & cfg_lane),
        .waddr(cfg_word[PB-1:0]),
        .wdata({NM{cfg_data[PW-1:0]}}),
        .raddr(pp),
        .rdata(w)
    );

    ram #(
        .WIDTH(AB),
        .LANES(NM),
        .DEPTH(BMAX),
        .INIT_FILE(BIAS_FILE)
    ) u_bias (
        .clk(clk),
        .we({NM{cfg_we && cfg_sel == 2'd2}} & cfg_lane),
        .waddr(cfg_word[VB-1:0]),
        .wdata({NM{cfg_data}}),
        .raddr(bias_addr),
        .rdata(bias)
    );

    // activation n is in word n / NM, lane n % NM
    wire [NM-1:0] cnt_lane;
    wire [GB-1:0] cnt_word;
    wire [GB-1:0] rd_word;

    generate
        if (NM > 1) begin : g_act_lanes
            reg [MB-1:0] rd_lane1;
            always @(posedge clk) rd_lane1 <= rd[MB-1:0];
            assign cnt_lane = {{(NM-1){1'b0}}, 1'b1} << cnt[MB-1:0];
            assign cnt_word = cnt[KB-1:MB];
            assign rd_word  = rd[KB-1:MB];
            assign a        = act[rd_lane1*XB +: XB];
        end else begin : g_act_single
            assign cnt_lane = 1'b1;
            assign cnt_word = cnt;
            assign rd_word  = rd;
            assign a        = act;
        end
    endgenerate

    ram #(
        .WIDTH(XB),
        .LANES(NM),
        .DEPTH(2 * AMAX / NM)
    ) u_activations (
        .clk(clk),
        .we(recv ? cnt_lane : {NM{sum_done}}),
        .waddr(recv ? {1'b0, cnt_word} : {~half, wr}),
        .wdata(recv ? {NM{x_data}} : sat),
        .raddr({half, rd_word}),
        .rdata(act)
    );

    // a layer's outputs go in sequence, over all positions
    always @(posedge clk) begin
        if      (start)    wr <= {GB{1'b0}};
        else if (sum_done) wr <= wr + 1'b1;
    end

// MACs
    wire [NM*AB-1:0] acc;

    generate
        if (SPARSE != 0) begin : g_sparse
            // cycle t + 1: the weight word brings the weight, the activation index and the last mark
            wire [KB-1:0] ks     = w[WB +: KB];
            wire          lasts  = w[WB+KB];
            reg           vs;                   // the word is valid
            reg           firsts;               // it is the first of an output
            reg  [KB-1:0] js;                   // the word's output
            reg  [VB-1:0] vps;                  // the output's bias
            reg  [VB-1:0] vps2;
            // cycle t + 2: the activation reaches the MAC, with the stored weight
            reg           v2;
            reg           first2;
            reg           last2;
            reg  [WB-1:0] w2;
            reg           done3;

            assign stop = vs & lasts & (js == ng_m1);
            assign rd   = ks;

            always @(posedge clk) begin
                vs <= rst ? 1'b0 : (state == RUN) & ~stop;
                if (start) begin
                    js     <= {KB{1'b0}};
                    firsts <= 1'b1;
                end else if (vs) begin
                    firsts <= lasts;
                    if (lasts) js <= js + 1'b1;
                end
                if      (state == LOAD) vps <= {VB{1'b0}};
                else if (vs & lasts)    vps <= vps + 1'b1;
                vps2   <= vps;
                v2     <= rst ? 1'b0 : vs;
                first2 <= firsts;
                last2  <= lasts;
                w2     <= w[WB-1:0];
                done3  <= rst ? 1'b0 : v2 & last2;
            end

            mac #(
                .XB(XB),
                .WB(WB),
                .AB(AB)
            ) u_mac (
                .clk(clk),
                .clr(v2 & first2),
                .en(v2),
                .x(a),
                .w(w2),
                .acc(acc)
            );

            assign bias_addr = vps2;
            assign sum_done  = done3;
        end else begin : g_full
            // cycle t + 1: the weights and the activation reach the MACs
            reg          v1;
            reg          first1;
            reg          last1;
            reg [VB-1:0] vp1;
            reg          done2;

            assign stop = 1'b0;
            assign rd   = window + k;

            always @(posedge clk) begin
                v1     <= rst ? 1'b0 : (state == RUN);
                first1 <= (k == 0);
                last1  <= last_k;
                vp1    <= vp;
                done2  <= rst ? 1'b0 : v1 & last1;
            end

            // what the window reads in the padding enters as zero (without padding zero_x is the constant 0)
            wire [XB-1:0] a_mac = zero_x ? {XB{1'b0}} : a;

            genvar m;
            for (m = 0; m < NM; m = m + 1) begin : g_mac
                mac #(
                    .XB(XB),
                    .WB(WB),
                    .AB(AB)
                ) u_mac (
                    .clk(clk),
                    .clr(v1 & first1),
                    .en(v1),
                    .x(a_mac),
                    .w(w[m*WB +: WB]),
                    .acc(acc[m*AB +: AB])
                );
            end

            assign bias_addr = vp1;
            assign sum_done  = done2;
        end
    endgenerate

// Bias, shift, ReLU and saturation
    localparam signed [AB-1:0] Y_MAX =  (1 <<< (XB - 1)) - 1;
    localparam signed [AB-1:0] Y_MIN = -(1 <<< (XB - 1));

    genvar n;
    generate for (n = 0; n < NM; n = n + 1) begin : g_out
        wire signed [AB-1:0] biased = $signed(acc[n*AB +: AB]) + $signed(bias[n*AB +: AB]);
        wire signed [AB-1:0] shifted;
        wire signed [AB-1:0] activ;

        if (FIXED_SHIFT < 0) begin : g_shift_var
            wire [SB-1:0] shift = cmd[2*KB+OB+SB-1:2*KB+OB];
            assign shifted = biased >>> shift;
        end else begin : g_shift_fixed
            assign shifted = biased >>> FIXED_SHIFT;
        end

        if (HAS_RELU != 0) begin : g_relu
            wire relu = cmd[2*KB+OB+DB];
            assign activ = (relu && shifted < 0) ? {AB{1'b0}} : shifted;
        end else begin : g_no_relu
            assign activ = shifted;
        end

        assign sat[n*XB +: XB] = (activ > Y_MAX) ? Y_MAX[XB-1:0] :
                                 (activ < Y_MIN) ? Y_MIN[XB-1:0] : activ[XB-1:0];
    end endgenerate

    always @(posedge clk) begin
        y_valid <= rst ? 1'b0 : sum_done & last_layer;
        y_data  <= sat;
    end

endmodule
