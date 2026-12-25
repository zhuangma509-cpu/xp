`timescale 1ns/1ps
// Phase-3 shared 8-lane VPU.
// One set of eight 35x21 multipliers serves four modes:
//   0 D_RESCALE, 1 U_RESCALE, 2 NORM_EST, 3 NORM_CORR.
// Pipeline: input edge -> 3 multiplier edges -> stage3 regs -> output regs
// (uniform 5-edge latency, II=1, no internal backpressure).
// Bypass/zero lanes keep the same valid pipeline and timing; multiplier
// inputs are driven to zero on those lanes.
module p3_vpu (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             in_valid,
    output wire             in_ready,
    input  wire [1:0]       in_mode,
    input  wire             in_qb,
    input  wire [1:0]       in_f,
    input  wire [2:0]       in_row,
    input  wire [8*19-1:0]  in_d1,
    input  wire [8*19-1:0]  in_d2,
    input  wire [8*16-1:0]  in_alpha8,
    input  wire [15:0]      in_alpha16,
    input  wire [8*35-1:0]  in_u,
    input  wire [20:0]      in_r,
    input  wire [8*21-1:0]  in_q0,
    // outputs
    output reg              out_valid,
    output reg  [1:0]       out_mode,
    output reg              out_qb,
    output reg  [1:0]       out_f,
    output reg  [2:0]       out_row,
    output reg  [8*21-1:0]  out_d,
    output reg  [8*35-1:0]  out_scaled,
    output reg  [8*21-1:0]  out_est,
    output reg  [127:0]     out_o,
    // correction debug (sample when out_valid && out_mode==3)
    output reg  [8*21-1:0]  dbg_q0,
    output reg  [8*22-1:0]  dbg_r0,
    output reg  [7:0]       dbg_fixup,
    output reg  [8*22-1:0]  dbg_q,
    output reg  [8*22-1:0]  dbg_r,
    output reg  [8*22-1:0]  dbg_y,
    output reg  [7:0]       dbg_sat,
    output reg  [127:0]     dbg_o,
    output reg  [7:0]       dbg_err,
    output reg              out_range_err,
    // statistics
    output reg  [31:0]      st_mul_lanes,
    output reg  [31:0]      st_bypass_lanes,
    output reg  [31:0]      st_zero_lanes,
    output reg  [31:0]      st_beats_mode0,
    output reg  [31:0]      st_beats_mode1,
    output reg  [31:0]      st_beats_mode2,
    output reg  [31:0]      st_beats_mode3
);
    localparam [1:0] M_D = 2'd0, M_U = 2'd1, M_EST = 2'd2, M_CORR = 2'd3;

    assign in_ready = 1'b1;

    // ------------------------------------------------------------------
    // Multiplier lanes: inputs combinational from current beat.
    // ------------------------------------------------------------------
    wire [8*56-1:0] p_bus;
    genvar gj;
    generate
        for (gj = 0; gj < 8; gj = gj + 1) begin : g_mul
            wire [15:0] a8 = in_alpha8[gj*16 +: 16];
            wire [15:0] a16 = in_alpha16;
            wire is_d = (in_mode == M_D);
            wire is_u = (in_mode == M_U);
            wire is_est = (in_mode == M_EST);
            wire is_corr = (in_mode == M_CORR);
            wire d_zero = is_d && (a8 == 16'd0);
            wire d_byp  = is_d && (a8 == 16'd32768);
            wire u_zero = is_u && (a16 == 16'd0);
            wire u_byp  = is_u && (a16 == 16'd32768);
            wire use_zero = d_zero | d_byp | u_zero | u_byp;
            wire [34:0] x_lane = !in_valid ? 35'd0 :
                is_d    ? (use_zero ? 35'd0 : {16'd0, in_d1[gj*19 +: 19]}) :
                is_u    ? (use_zero ? 35'd0 : in_u[gj*35 +: 35]) :
                is_est  ? in_u[gj*35 +: 35] :
                is_corr ? {14'd0, in_q0[gj*21 +: 21]} : 35'd0;
            wire [20:0] y_lane = !in_valid ? 21'd0 :
                is_d    ? (use_zero ? 21'd0 : {5'd0, a8}) :
                is_u    ? (use_zero ? 21'd0 : {5'd0, a16}) :
                is_est  ? in_r :
                is_corr ? in_r : 21'd0;
            p3_mul35 u_mul (
                .clk(clk), .x(x_lane), .y(y_lane),
                .p(p_bus[gj*56 +: 56])
            );
        end
    endgenerate

    // ------------------------------------------------------------------
    // Sideband pipelines aligned with multiplier p.
    // ------------------------------------------------------------------
    reg        v_s0, v_s1, v_s2, v_s3;
    reg [1:0]  mode_s0, mode_s1, mode_s2, mode_s3;
    reg        qb_s0, qb_s1, qb_s2, qb_s3;
    reg [1:0]  f_s0, f_s1, f_s2, f_s3;
    reg [2:0]  row_s0, row_s1, row_s2, row_s3;
    reg [8*19-1:0] d1_s0, d1_s1, d1_s2;
    reg [8*19-1:0] d2_s0, d2_s1, d2_s2;
    reg [8*16-1:0] alpha8_s0, alpha8_s1, alpha8_s2;
    reg [15:0]     alpha16_s0, alpha16_s1, alpha16_s2;
    reg [8*35-1:0] u_s0, u_s1, u_s2;
    reg [20:0]     r_s0, r_s1, r_s2;
    reg [8*21-1:0] q0_s0, q0_s1, q0_s2;

    // Stage-3 register bank (one post-multiply stage).
    reg [8*21-1:0] res_d_s3;
    reg [8*35-1:0] res_u_s3;
    reg [8*21-1:0] res_est_s3;
    reg [8*21-1:0] c_q0_s3;
    reg [8*22-1:0] c_r0_s3, c_q_s3, c_r_s3;
    reg [7:0]      c_fixup_s3, c_err_s3;
    reg [20:0]     c_d_s3;
    reg            range_err_s3;

    // ------------------------------------------------------------------
    // Stage-3 combinational computation from p_bus and sideband s2.
    // ------------------------------------------------------------------
    reg [8*21-1:0] res_d_c;
    reg [8*35-1:0] res_u_c;
    reg [8*21-1:0] res_est_c;
    reg [8*21-1:0] c_q0_c;
    reg [8*22-1:0] c_r0_c, c_q_c, c_r_c;
    reg [7:0]      c_fixup_c, c_err_c;
    reg            range_err_c;

    integer k;
    reg [55:0] pj;
    reg [34:0] uj;
    reg [20:0] q0j;
    reg [18:0] d1j, d2j;
    reg [15:0] aj8;
    reg [20:0] raw_d, contrib, dfin;
    reg [21:0] dsum;
    reg [34:0] raw_u, scaled_u;
    reg [55:0] n_wide, d_ext56, d2_ext56, rem0_c, rwide_c, twod56;
    reg [21:0] qfix;
    always @* begin
        res_d_c = {8*21{1'b0}};
        res_u_c = {8*35{1'b0}};
        res_est_c = {8*21{1'b0}};
        c_q0_c = {8*21{1'b0}};
        c_r0_c = {8*22{1'b0}};
        c_q_c = {8*22{1'b0}};
        c_r_c = {8*22{1'b0}};
        c_fixup_c = 8'd0;
        c_err_c = 8'd0;
        range_err_c = 1'b0;
        for (k = 0; k < 8; k = k + 1) begin
            pj = p_bus[k*56 +: 56];
            uj = u_s2[k*35 +: 35];
            q0j = q0_s2[k*21 +: 21];
            d1j = d1_s2[k*19 +: 19];
            d2j = d2_s2[k*19 +: 19];
            aj8 = alpha8_s2[k*16 +: 16];

            // D rescale contribution: RNE(D1*A / 2^14), align D2.
            raw_d = {1'b0, pj[34:14]} + {20'd0, (pj[13] && ((|pj[12:0]) || pj[14]))};
            if (aj8 == 16'd0)
                contrib = 21'd0;
            else if (aj8 == 16'd32768)
                contrib = {1'b0, d1j, 1'b0};
            else
                contrib = raw_d;
            dsum = {1'b0, d2j, 1'b0} + {1'b0, contrib};
            if ((dsum > 22'd1048576) || (dsum < 22'd65536))
                range_err_c = 1'b1;
            res_d_c[k*21 +: 21] = dsum[20:0];

            // U rescale: RNE(U1*A / 2^15).
            raw_u = pj[49:15] + {34'd0, (pj[14] && ((|pj[13:0]) || pj[15]))};
            if (alpha16_s2 == 16'd0)
                scaled_u = 35'd0;
            else if (alpha16_s2 == 16'd32768)
                scaled_u = uj;
            else
                scaled_u = raw_u;
            res_u_c[k*35 +: 35] = scaled_u;

            // Normalization estimate quotient q0 = (U*R) >> 35.
            res_est_c[k*21 +: 21] = pj[55:35];

            // Normalization correction from q0 and D, using delayed U.
            n_wide = {20'd0, uj, 1'b0};
            d_ext56 = {35'd0, r_s2};
            d2_ext56 = {34'd0, r_s2, 1'b0};
            rem0_c = n_wide - pj;
            if ((n_wide < pj) || (rem0_c >= d2_ext56)) begin
                c_err_c[k] = 1'b1;
            end
            if ((n_wide >= pj) && (rem0_c >= d_ext56)) begin
                rwide_c = rem0_c - d_ext56;
                c_fixup_c[k] = 1'b1;
            end else begin
                rwide_c = rem0_c;
                c_fixup_c[k] = 1'b0;
            end
            qfix = {1'b0, q0j} + {21'd0, c_fixup_c[k]};
            c_q0_c[k*21 +: 21] = q0j;
            c_r0_c[k*22 +: 22] = rem0_c[21:0];
            c_q_c[k*22 +: 22] = qfix;
            c_r_c[k*22 +: 22] = rwide_c[21:0];
        end
    end

    // Stage-4 combinational final round-to-even and saturation for CORR.
    reg [127:0] o_c;
    reg [8*22-1:0] y_c;
    reg [7:0] sat_c;
    reg [22:0] twice23;
    reg [22:0] d23;
    reg [21:0] q22, r22;
    reg inc_r;
    reg [22:0] y_ext;
    integer m;
    always @* begin
        o_c = 128'd0;
        y_c = {8*22{1'b0}};
        sat_c = 8'd0;
        for (m = 0; m < 8; m = m + 1) begin
            q22 = c_q_s3[m*22 +: 22];
            r22 = c_r_s3[m*22 +: 22];
            d23 = {2'b00, c_d_s3};
            twice23 = {r22, 1'b0};
            inc_r = (twice23 > d23) || ((twice23 == d23) && q22[0]);
            y_ext = {1'b0, q22} + {22'd0, inc_r};
            if (|y_ext[22:16]) begin
                sat_c[m] = 1'b1;
                o_c[m*16 +: 16] = 16'hffff;
                y_c[m*22 +: 22] = y_ext[21:0];
            end else begin
                o_c[m*16 +: 16] = y_ext[15:0];
                y_c[m*22 +: 22] = y_ext[21:0];
            end
        end
    end

    // Input statistics (combinational per beat).
    reg [3:0] in_mul_cnt, in_byp_cnt, in_zero_cnt;
    integer n;
    always @* begin
        in_mul_cnt = 4'd0;
        in_byp_cnt = 4'd0;
        in_zero_cnt = 4'd0;
        if (in_valid) begin
            case (in_mode)
                M_D: begin
                    for (n = 0; n < 8; n = n + 1) begin
                        if (in_alpha8[n*16 +: 16] == 16'd0)
                            in_zero_cnt = in_zero_cnt + 4'd1;
                        else if (in_alpha8[n*16 +: 16] == 16'd32768)
                            in_byp_cnt = in_byp_cnt + 4'd1;
                        else
                            in_mul_cnt = in_mul_cnt + 4'd1;
                    end
                end
                M_U: begin
                    if (in_alpha16 == 16'd0)
                        in_zero_cnt = 4'd8;
                    else if (in_alpha16 == 16'd32768)
                        in_byp_cnt = 4'd8;
                    else
                        in_mul_cnt = 4'd8;
                end
                default: begin
                    in_mul_cnt = 4'd8;
                end
            endcase
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            v_s0 <= 1'b0; v_s1 <= 1'b0; v_s2 <= 1'b0; v_s3 <= 1'b0;
            mode_s0 <= 2'd0; mode_s1 <= 2'd0; mode_s2 <= 2'd0; mode_s3 <= 2'd0;
            qb_s0 <= 1'b0; qb_s1 <= 1'b0; qb_s2 <= 1'b0; qb_s3 <= 1'b0;
            f_s0 <= 2'd0; f_s1 <= 2'd0; f_s2 <= 2'd0; f_s3 <= 2'd0;
            row_s0 <= 3'd0; row_s1 <= 3'd0; row_s2 <= 3'd0; row_s3 <= 3'd0;
            d1_s0 <= 0; d1_s1 <= 0; d1_s2 <= 0;
            d2_s0 <= 0; d2_s1 <= 0; d2_s2 <= 0;
            alpha8_s0 <= 0; alpha8_s1 <= 0; alpha8_s2 <= 0;
            alpha16_s0 <= 0; alpha16_s1 <= 0; alpha16_s2 <= 0;
            u_s0 <= 0; u_s1 <= 0; u_s2 <= 0;
            r_s0 <= 0; r_s1 <= 0; r_s2 <= 0;
            q0_s0 <= 0; q0_s1 <= 0; q0_s2 <= 0;
            res_d_s3 <= 0; res_u_s3 <= 0; res_est_s3 <= 0;
            c_q0_s3 <= 0; c_r0_s3 <= 0; c_q_s3 <= 0; c_r_s3 <= 0;
            c_fixup_s3 <= 0; c_err_s3 <= 0; c_d_s3 <= 0; range_err_s3 <= 1'b0;
            out_valid <= 1'b0; out_mode <= 2'd0; out_qb <= 1'b0;
            out_f <= 2'd0; out_row <= 3'd0;
            out_d <= 0; out_scaled <= 0; out_est <= 0; out_o <= 128'd0;
            dbg_q0 <= 0; dbg_r0 <= 0; dbg_fixup <= 0; dbg_q <= 0;
            dbg_r <= 0; dbg_y <= 0; dbg_sat <= 0; dbg_o <= 128'd0;
            dbg_err <= 0; out_range_err <= 1'b0;
            st_mul_lanes <= 0; st_bypass_lanes <= 0; st_zero_lanes <= 0;
            st_beats_mode0 <= 0; st_beats_mode1 <= 0;
            st_beats_mode2 <= 0; st_beats_mode3 <= 0;
        end else begin
            // Shift pipeline valid bits.
            v_s0 <= in_valid;
            v_s1 <= v_s0;
            v_s2 <= v_s1;
            v_s3 <= v_s2;

            // Shift sideband registers.
            mode_s0 <= in_mode; mode_s1 <= mode_s0; mode_s2 <= mode_s1;
            qb_s0 <= in_qb; qb_s1 <= qb_s0; qb_s2 <= qb_s1;
            f_s0 <= in_f; f_s1 <= f_s0; f_s2 <= f_s1;
            row_s0 <= in_row; row_s1 <= row_s0; row_s2 <= row_s1;
            d1_s0 <= in_d1; d1_s1 <= d1_s0; d1_s2 <= d1_s1;
            d2_s0 <= in_d2; d2_s1 <= d2_s0; d2_s2 <= d2_s1;
            alpha8_s0 <= in_alpha8; alpha8_s1 <= alpha8_s0; alpha8_s2 <= alpha8_s1;
            alpha16_s0 <= in_alpha16; alpha16_s1 <= alpha16_s0; alpha16_s2 <= alpha16_s1;
            u_s0 <= in_u; u_s1 <= u_s0; u_s2 <= u_s1;
            r_s0 <= in_r; r_s1 <= r_s0; r_s2 <= r_s1;
            q0_s0 <= in_q0; q0_s1 <= q0_s0; q0_s2 <= q0_s1;

            // Stage-3 registers.
            if (v_s2) begin
                mode_s3 <= mode_s2;
                qb_s3 <= qb_s2;
                f_s3 <= f_s2;
                row_s3 <= row_s2;
                res_d_s3 <= res_d_c;
                res_u_s3 <= res_u_c;
                res_est_s3 <= res_est_c;
                c_q0_s3 <= c_q0_c;
                c_r0_s3 <= c_r0_c;
                c_q_s3 <= c_q_c;
                c_r_s3 <= c_r_c;
                c_fixup_s3 <= c_fixup_c;
                c_err_s3 <= c_err_c;
                c_d_s3 <= r_s2;
                range_err_s3 <= range_err_c;
            end

            // Stage-4 output registers.
            out_valid <= v_s3;
            if (v_s3) begin
                out_mode <= mode_s3;
                out_qb <= qb_s3;
                out_f <= f_s3;
                out_row <= row_s3;
                out_d <= res_d_s3;
                out_scaled <= res_u_s3;
                out_est <= res_est_s3;
                out_o <= o_c;
                dbg_q0 <= c_q0_s3;
                dbg_r0 <= c_r0_s3;
                dbg_fixup <= c_fixup_s3;
                dbg_q <= c_q_s3;
                dbg_r <= c_r_s3;
                dbg_y <= y_c;
                dbg_sat <= sat_c;
                dbg_o <= o_c;
                dbg_err <= c_err_s3;
                out_range_err <= range_err_s3;
            end

            // Statistics.
            if (in_valid) begin
                st_mul_lanes <= st_mul_lanes + {28'd0, in_mul_cnt};
                st_bypass_lanes <= st_bypass_lanes + {28'd0, in_byp_cnt};
                st_zero_lanes <= st_zero_lanes + {28'd0, in_zero_cnt};
                case (in_mode)
                    M_D:    st_beats_mode0 <= st_beats_mode0 + 32'd1;
                    M_U:    st_beats_mode1 <= st_beats_mode1 + 32'd1;
                    M_EST:  st_beats_mode2 <= st_beats_mode2 + 32'd1;
                    M_CORR: st_beats_mode3 <= st_beats_mode3 + 32'd1;
                endcase
            end
        end
    end
endmodule
