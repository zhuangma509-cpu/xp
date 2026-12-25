`timescale 1ns/1ps
// Phase-2 online Softmax frontend (row-at-a-time, two 8-key blocks per query block).
// Inputs one row of 8 S scores (37-bit each), computes 8->4->2->1 max, diff, and
// reuses one 8-lane Exp unit for P and (block 1) alpha. Old m is stored per row
// only after being read/latched; reset invalidates old m without relying on data clear.
module softmax_frontend #(
    parameter EXP_MODE = 0
) (
    input  wire         clk,
    input  wire         rst_n,
    // row request
    input  wire         in_valid,
    output wire         in_ready,
    input  wire [2:0]   in_row_idx,
    input  wire         in_q_id,
    input  wire         in_kv_id,     // block 0 or 1
    input  wire [295:0] in_s,         // col j at [j*37 +: 37]
    // row result
    output wire         out_valid,
    input  wire         out_ready,
    output wire [2:0]   out_row_idx,
    output wire         out_q_id,
    output wire         out_kv_id,
    output wire [295:0] out_s,
    output wire [36:0]  out_m0,
    output wire [36:0]  out_m_final,
    output wire [15:0]  out_alpha,
    output wire         out_bypass,
    output wire [18:0]  out_d_block,  // D1 or D2 (19-bit local sum)
    output wire [127:0] out_p         // col j at [j*16 +: 16]
);
    localparam S_IDLE = 3'd0, S_SEND_P = 3'd1, S_WAIT_P = 3'd2,
               S_SEND_A = 3'd3, S_WAIT_A = 3'd4, S_OUT = 3'd5;
    reg [2:0] state;
    reg [2:0] row_r;
    reg q_r, kv_r;
    reg [295:0] s_r;
    reg [295:0] diff_r;
    reg [36:0] old_m_r, m0_r, mfinal_r, alpha_diff_r;
    reg bypass_r;
    reg [127:0] p_r;
    reg [15:0] alpha_r;
    reg [18:0] d_block_r;

    // 8 old-m registers with validity protection
    reg [36:0] m_store [0:7];
    reg [7:0]  m_valid;

    // combinatorial max reduction 8 -> 4 -> 2 -> 1 (explicit stages)
    wire [36:0] s0 = in_s[0*37 +: 37], s1 = in_s[1*37 +: 37];
    wire [36:0] s2 = in_s[2*37 +: 37], s3 = in_s[3*37 +: 37];
    wire [36:0] s4 = in_s[4*37 +: 37], s5 = in_s[5*37 +: 37];
    wire [36:0] s6 = in_s[6*37 +: 37], s7 = in_s[7*37 +: 37];
    wire [36:0] mx1_0 = (s0 > s1) ? s0 : s1;
    wire [36:0] mx1_1 = (s2 > s3) ? s2 : s3;
    wire [36:0] mx1_2 = (s4 > s5) ? s4 : s5;
    wire [36:0] mx1_3 = (s6 > s7) ? s6 : s7;
    wire [36:0] mx2_0 = (mx1_0 > mx1_1) ? mx1_0 : mx1_1;
    wire [36:0] mx2_1 = (mx1_2 > mx1_3) ? mx1_2 : mx1_3;
    wire [36:0] block_max = (mx2_0 > mx2_1) ? mx2_0 : mx2_1;

    wire [36:0] old_m_in = (in_kv_id && m_valid[in_row_idx]) ? m_store[in_row_idx] : 37'd0;
    wire [36:0] m_new_in = (in_kv_id && (old_m_in > block_max)) ? old_m_in : block_max;

    // Score-dependent subtraction and bypass detection are evaluated from
    // registered s_r/mfinal_r in S_SEND_P, taking the carry chain off the
    // score-buffer to softmax capture path without changing cycle count.
    reg [295:0] diff_send;
    integer di;
    always @* begin
        for (di = 0; di < 8; di = di + 1)
            diff_send[di*37 +: 37] = mfinal_r - s_r[di*37 +: 37];
    end
    wire [36:0] alpha_diff_send = mfinal_r - old_m_r;
    wire bypass_send = kv_r && (mfinal_r == old_m_r);

    // 8-lane Exp unit shared between P and alpha
    reg         exp_in_valid;
    reg  [295:0] exp_in_d;
    reg  [15:0] exp_in_tag;
    wire        exp_in_ready;
    wire        exp_out_valid;
    reg         exp_out_ready;
    wire [127:0] exp_out_exp;
    wire [15:0] exp_out_tag;

    always @* begin
        exp_in_valid = 1'b0;
        exp_in_d = 296'd0;
        exp_in_tag = {q_r, kv_r, row_r, 9'd0, 2'b00};
        exp_out_ready = 1'b0;
        if (state == S_SEND_P) begin
            exp_in_valid = 1'b1;
            exp_in_d = diff_send;
            exp_in_tag = {q_r, kv_r, row_r, 9'd0, 2'b00};
        end else if (state == S_WAIT_P) begin
            exp_out_ready = 1'b1;
        end else if (state == S_SEND_A) begin
            exp_in_valid = 1'b1;
            exp_in_d = {259'd0, alpha_diff_r};
            exp_in_tag = {q_r, kv_r, row_r, 9'd0, 2'b01};
        end else if (state == S_WAIT_A) begin
            exp_out_ready = 1'b1;
        end
    end

    exp8_row #(.EXP_MODE(EXP_MODE), .TAG_W(16)) u_exp8 (
        .clk(clk), .rst_n(rst_n),
        .in_valid(exp_in_valid), .in_ready(exp_in_ready),
        .in_d(exp_in_d), .in_tag(exp_in_tag),
        .out_valid(exp_out_valid), .out_ready(exp_out_ready),
        .out_exp(exp_out_exp), .out_tag(exp_out_tag)
    );

    reg [18:0] sum_p_c;
    integer si;
    always @* begin
        sum_p_c = 19'd0;
        for (si = 0; si < 8; si = si + 1)
            sum_p_c = sum_p_c + {3'b000, exp_out_exp[si*16 +: 16]};
    end

    integer ri;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= S_IDLE;
            row_r <= 3'd0; q_r <= 1'b0; kv_r <= 1'b0;
            s_r <= 296'd0; diff_r <= 296'd0;
            old_m_r <= 37'd0; m0_r <= 37'd0; mfinal_r <= 37'd0;
            alpha_diff_r <= 37'd0; bypass_r <= 1'b0;
            p_r <= 128'd0; alpha_r <= 16'd0; d_block_r <= 19'd0;
            m_valid <= 8'd0;
            for (ri = 0; ri < 8; ri = ri + 1)
                m_store[ri] <= 37'd0;
        end else begin
            case (state)
                S_IDLE: begin
                    if (in_valid) begin
                        row_r <= in_row_idx;
                        q_r <= in_q_id;
                        kv_r <= in_kv_id;
                        s_r <= in_s;
                        old_m_r <= old_m_in;
                        m0_r <= in_kv_id ? old_m_in : m_new_in;
                        mfinal_r <= m_new_in;
                        diff_r <= 296'd0;
                        alpha_diff_r <= 37'd0;
                        bypass_r <= 1'b0;
                        alpha_r <= 16'd0;
                        state <= S_SEND_P;
                    end
                end
                S_SEND_P: begin
                    diff_r <= diff_send;
                    alpha_diff_r <= alpha_diff_send;
                    bypass_r <= bypass_send;
                    alpha_r <= bypass_send ? 16'd32768 : 16'd0;
                    if (exp_in_ready)
                        state <= S_WAIT_P;
                end
                S_WAIT_P: begin
                    if (exp_out_valid && exp_out_ready) begin
                        p_r <= exp_out_exp;
                        d_block_r <= sum_p_c;
                        if (kv_r && !bypass_r)
                            state <= S_SEND_A;
                        else
                            state <= S_OUT;
                    end
                end
                S_SEND_A: begin
                    if (exp_in_ready)
                        state <= S_WAIT_A;
                end
                S_WAIT_A: begin
                    if (exp_out_valid && exp_out_ready) begin
                        alpha_r <= exp_out_exp[15:0];
                        state <= S_OUT;
                    end
                end
                S_OUT: begin
                    if (out_ready) begin
                        m_store[row_r] <= mfinal_r;
                        m_valid[row_r] <= 1'b1;
                        state <= S_IDLE;
                    end
                end
                default: state <= S_IDLE;
            endcase
        end
    end

    assign in_ready = (state == S_IDLE);
    assign out_valid = (state == S_OUT);
    assign out_row_idx = row_r;
    assign out_q_id = q_r;
    assign out_kv_id = kv_r;
    assign out_s = s_r;
    assign out_m0 = m0_r;
    assign out_m_final = mfinal_r;
    assign out_alpha = alpha_r;
    assign out_bypass = bypass_r;
    assign out_d_block = d_block_r;
    assign out_p = p_r;
endmodule
