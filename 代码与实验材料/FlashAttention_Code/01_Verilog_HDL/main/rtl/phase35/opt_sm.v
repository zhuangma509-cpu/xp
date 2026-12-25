`timescale 1ns/1ps
// Phase-3.5 block softmax engine.
// Captures eight 37-bit QK rows, builds local max with an 8->4->2->1 tree,
// keeps history max m0/mf, and drains one block as:
//   kb=1: one 8-lane alpha difference batch followed by eight P-row batches;
//   kb=0: eight P-row batches (the initial go cycle only primes the pipeline).
// A single block-level start/ready handshake launches the whole stream.
// State freezes synchronously when the output is stalled (ce=0).
module opt_sm #(
    parameter E = 0
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         capture,
    input  wire [2:0]   cr,
    input  wire [295:0] scores,
    input  wire         start,
    input  wire         kv,
    input  wire         qb,
    output wire         ready,
    output wire [2:0]   rd,
    input  wire [295:0] sd,
    output wire         valid,
    input  wire         accept,
    output wire [2:0]   row,
    output wire         qtag,
    output wire         ktag,
    output wire [36:0]  old,
    output wire [36:0]  fin,
    output wire [15:0]  alpha,
    output wire         bypass,
    output wire [18:0]  denom,
    output wire [127:0] weights,
    output reg  [15:0]  dbg_go_count,
    output reg  [15:0]  dbg_exp_batches,
    output reg  [15:0]  dbg_alpha_batches,
    output reg  [15:0]  dbg_p_batches,
    output reg  [15:0]  dbg_valid_batches
);
    function [36:0] mx(input [36:0] a, input [36:0] b);
    begin
        mx = (a > b) ? a : b;
    end
    endfunction

    // Max reduction tree + history maxima.
    reg [36:0] pairs [0:3];
    reg [36:0] halves [0:1];
    reg [36:0] localmax;
    reg [36:0] m0 [0:7];
    reg [36:0] mf [0:7];
    reg [2:0]  mr [0:2];
    reg [2:0]  mv;
    reg [7:0]  mask;
    integer i;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            mv <= 3'd0;
            mask <= 8'd0;
            mr[0] <= 3'd0; mr[1] <= 3'd0; mr[2] <= 3'd0;
            localmax <= 37'd0;
            for (i = 0; i < 4; i = i + 1) pairs[i] <= 37'd0;
            halves[0] <= 37'd0; halves[1] <= 37'd0;
            for (i = 0; i < 8; i = i + 1) begin
                m0[i] <= 37'd0;
                mf[i] <= 37'd0;
            end
        end else begin
            mv <= {mv[1:0], capture};
            if (capture) begin
                mr[0] <= cr;
                for (i = 0; i < 4; i = i + 1)
                    pairs[i] <= mx(scores[74*i +: 37], scores[74*i+37 +: 37]);
            end
            if (mv[0]) begin
                mr[1] <= mr[0];
                halves[0] <= mx(pairs[0], pairs[1]);
                halves[1] <= mx(pairs[2], pairs[3]);
            end
            if (mv[1]) begin
                mr[2] <= mr[1];
                localmax <= mx(halves[0], halves[1]);
            end
            if (mv[2]) begin
                if (!kv)
                    m0[mr[2]] <= localmax;
                mf[mr[2]] <= kv ? mx(m0[mr[2]], localmax) : localmax;
                mask[mr[2]] <= 1'b1;
            end
            if (start && ready)
                mask <= 8'd0;
        end
    end

    // Batch sequencer and four-stage Exp lane pipeline.
    reg [3:0]  count;
    reg [5:0]  live;
    reg [3:0]  meta [0:5];
    reg [295:0] dif;
    wire [127:0] result;
    reg [127:0] av, pr;
    reg [18:0]  ps;
    reg         tag_qb, tag_kv;
    wire ce = !valid || accept;
    assign ready = (&mask) && !count[3] && (count[2:0] == 3'd0) && !(|live);
    wire go = start && ready;
    assign rd = count[2:0] - 3'd1;

    genvar l;
    generate
        for (l = 0; l < 8; l = l + 1) begin : g_lane
            opt_exp_lane #(.E(E)) u_lane (
                .clk(clk), .ce(ce), .d(dif[37*l +: 37]), .z(result[16*l +: 16])
            );
        end
    endgenerate

    function [18:0] sum8(input [127:0] p);
        integer j;
        begin
            sum8 = 19'd0;
            for (j = 0; j < 8; j = j + 1)
                sum8 = sum8 + {3'd0, p[16*j +: 16]};
        end
    endfunction

    integer a;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count <= 4'd0;
            live <= 6'd0;
            dif <= 296'd0;
            av <= 128'd0;
            pr <= 128'd0;
            ps <= 19'd0;
            tag_qb <= 1'b0;
            tag_kv <= 1'b0;
            dbg_go_count <= 16'd0;
            dbg_exp_batches <= 16'd0;
            dbg_alpha_batches <= 16'd0;
            dbg_p_batches <= 16'd0;
            dbg_valid_batches <= 16'd0;
            for (a = 0; a < 6; a = a + 1) meta[a] <= 4'd0;
        end else if (ce) begin
            if (go) begin
                count <= 4'd1;
                tag_qb <= qb;
                tag_kv <= kv;
                dbg_go_count <= dbg_go_count + 16'd1;
                if (kv)
                    dbg_alpha_batches <= dbg_alpha_batches + 16'd1;
            end else if (count != 4'd0) begin
                count <= (count == 4'd8) ? 4'd0 : (count + 4'd1);
                dbg_p_batches <= dbg_p_batches + 16'd1;
            end
            dbg_exp_batches <= dbg_exp_batches +
                ((go && kv) ? 16'd1 : 16'd0) +
                ((count != 4'd0) ? 16'd1 : 16'd0);
            if (valid && accept)
                dbg_valid_batches <= dbg_valid_batches + 16'd1;
            live <= {live[4:0], (go && kv) || (count != 4'd0)};
            meta[0] <= {go, rd};
            for (a = 1; a <= 5; a = a + 1)
                meta[a] <= meta[a-1];
            for (a = 0; a < 8; a = a + 1)
                dif[37*a +: 37] <= go ? (mf[a] - m0[a]) : (mf[rd] - sd[37*a +: 37]);
            if (live[4]) begin
                if (meta[4][3])
                    av <= result;
                else begin
                    pr <= result;
                    ps <= sum8(result);
                end
            end
        end
    end

    assign valid = live[5] && !meta[5][3];
    assign row = meta[5][2:0];
    assign qtag = tag_qb;
    assign ktag = tag_kv;
    assign old = m0[row];
    assign fin = mf[row];
    assign bypass = tag_kv && (old == fin);
    assign alpha = tag_kv ? av[16*row +: 16] : 16'd0;
    assign weights = pr;
    assign denom = ps;

`ifndef SYNTHESIS
    always @(posedge clk) begin
        if (rst_n) begin
            if (go && !ready)
                $error("opt_sm: go without ready");
            if (valid && !live[5])
                $error("opt_sm: valid without live metadata");
            if (count > 4'd8)
                $error("opt_sm: batch sequence length overflow");
        end
    end

    // Backpressure hold check: when valid is not accepted, every result and
    // metadata output must stay unchanged until the handshake completes.
    reg        hold_chk;
    reg [2:0]  hold_row;
    reg        hold_qb, hold_kv;
    reg [36:0] hold_old, hold_fin;
    reg [15:0] hold_alpha;
    reg        hold_bypass;
    reg [18:0] hold_denom;
    reg [127:0] hold_weights;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            hold_chk <= 1'b0;
            hold_row <= 3'd0;
            hold_qb <= 1'b0; hold_kv <= 1'b0;
            hold_old <= 37'd0; hold_fin <= 37'd0;
            hold_alpha <= 16'd0; hold_bypass <= 1'b0;
            hold_denom <= 19'd0; hold_weights <= 128'd0;
        end else begin
            if (hold_chk) begin
                if (!valid || (row !== hold_row) || (qtag !== hold_qb) ||
                    (ktag !== hold_kv) || (old !== hold_old) || (fin !== hold_fin) ||
                    (alpha !== hold_alpha) || (bypass !== hold_bypass) ||
                    (denom !== hold_denom) || (weights !== hold_weights))
                    $error("opt_sm: output changed while stalled");
            end
            hold_chk <= valid && !accept;
            if (valid && !accept) begin
                hold_row <= row;
                hold_qb <= qtag; hold_kv <= ktag;
                hold_old <= old; hold_fin <= fin;
                hold_alpha <= alpha; hold_bypass <= bypass;
                hold_denom <= denom; hold_weights <= weights;
            end
        end
    end
`endif
endmodule
