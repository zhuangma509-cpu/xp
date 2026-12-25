`timescale 1ns/1ps
// Phase-3 backend: U/history/estimate storage, shared VPU sequencing,
// dual reciprocal control, exact normalization and output FIFO.
//
// U RAM: 32 x 280-bit rows at address 4*row+f, lane j = dimension 8*f+j.
// Synchronous 1-cycle read port and a separate write port.  The schedule
// guarantees read and write addresses never collide in the same cycle
// (monitored by dbg_u_collision).
// History: 8 x 280-bit with valid/f/qb tags, consumed once by PV kb=1.
// Estimate: 8 x 168-bit q0 with valid/f tags.
module p3_backend (
    input  wire             clk,
    input  wire             rst_n,

    // Per-query-block lifecycle
    input  wire             grp_start,
    input  wire             grp_qb,

    // Softmax commit (p_cache write happens in core on the same handshake)
    input  wire             sm_valid,
    input  wire             sm_qb,
    input  wire             sm_kb,
    input  wire [2:0]       sm_row,
    input  wire [15:0]      sm_alpha,
    input  wire [18:0]      sm_dblock,

    // PV array row input
    input  wire             pv_valid,
    output wire             pv_ready,
    input  wire             pv_qb,
    input  wire             pv_kb,
    input  wire [1:0]       pv_f,
    input  wire [2:0]       pv_row,
    input  wire [295:0]     pv_data,

    // Output FIFO head (core/top dequeues only on actual SRAM write grant)
    output wire             out_valid,
    input  wire             out_ready,
    output wire             out_qb,
    output wire [1:0]       out_f,
    output wire [2:0]       out_row,
    output wire [127:0]     out_o,
    output wire [4:0]       fifo_count_o,

    // Completion / status
    output wire             norm_done_seen_o,
    output wire             grp_idle_o,
    output wire             inv_busy_o,

    // Debug / telemetry
    output wire [4:0]       dbg_fifo_peak,
    output wire [31:0]      dbg_vpu_mul_lanes,
    output wire [31:0]      dbg_vpu_bypass_lanes,
    output wire [31:0]      dbg_vpu_zero_lanes,
    output wire [31:0]      dbg_vpu_beats_mode0,
    output wire [31:0]      dbg_vpu_beats_mode1,
    output wire [31:0]      dbg_vpu_beats_mode2,
    output wire [31:0]      dbg_vpu_beats_mode3,
    output wire [15:0]      dbg_hist_writes,
    output wire [15:0]      dbg_u1_writes,
    output wire [15:0]      dbg_u_merges,
    output wire [15:0]      dbg_corr_enq,
    output wire [15:0]      dbg_err_u_overflow,
    output wire [15:0]      dbg_err_d_range,
    output wire [15:0]      dbg_err_u_collision,
    output wire [15:0]      dbg_err_fifo,
    output wire [15:0]      dbg_err_est_stale,
    output wire [15:0]      dbg_err_hist_stale,
    output wire [15:0]      dbg_err_seq,
    output wire [15:0]      dbg_inv_tx_count,
    output wire [15:0]      dbg_inv_even_out,
    output wire [15:0]      dbg_inv_odd_out,
    output wire [7:0]       dbg_inv_r_valid,

    // Event pulses for intermediate comparison
    output reg              ev_d_valid,
    output reg              ev_d_qb,
    output reg  [8*21-1:0]  ev_d_data,
    output reg              ev_inv_valid,
    output reg              ev_inv_qb,
    output reg  [8*21-1:0]  ev_inv_r,
    output reg              ev_merge_valid,
    output reg              ev_merge_qb,
    output reg  [1:0]       ev_merge_f,
    output reg  [2:0]       ev_merge_row,
    output reg  [8*35-1:0]  ev_merge_u,
    output reg              ev_corr_valid,
    output reg              ev_corr_qb,
    output reg  [1:0]       ev_corr_f,
    output reg  [2:0]       ev_corr_row,
    output reg  [8*21-1:0]  ev_corr_q0,
    output reg  [8*22-1:0]  ev_corr_r0,
    output reg  [7:0]       ev_corr_fixup,
    output reg  [8*22-1:0]  ev_corr_q,
    output reg  [8*22-1:0]  ev_corr_r,
    output reg  [8*22-1:0]  ev_corr_y,
    output reg  [7:0]       ev_corr_sat,
    output reg  [127:0]     ev_corr_o,
    output reg  [7:0]       ev_corr_err
);
    localparam integer FIFO_DEPTH = 16;
    localparam [4:0] FIFO_DEPTH_5 = 5'd16;
    localparam [1:0] M_D = 2'd0, M_U = 2'd1, M_EST = 2'd2, M_CORR = 2'd3;
    localparam [1:0] J_HIST = 2'd0, J_EST = 2'd1, J_CORR = 2'd2;

    reg cur_qb;

    // ------------------------------------------------------------------
    // Per-group arrays: D1, D2, A, D, R.
    // ------------------------------------------------------------------
    reg [18:0] d1_arr [0:7];
    reg [18:0] d2_arr [0:7];
    reg [15:0] a_arr  [0:7];
    reg [20:0] d_arr  [0:7];
    reg [20:0] r_arr  [0:7];
    reg [7:0]  d1_set;
    reg [7:0]  d2_set;

    reg [8*19-1:0] d1_pack, d2_pack;
    reg [8*16-1:0] a_pack;
    reg [8*21-1:0] d_pack, r_pack;
    integer pi;
    always @* begin
        d1_pack = {8*19{1'b0}};
        d2_pack = {8*19{1'b0}};
        a_pack  = {8*16{1'b0}};
        d_pack  = {8*21{1'b0}};
        r_pack  = {8*21{1'b0}};
        for (pi = 0; pi < 8; pi = pi + 1) begin
            d1_pack[pi*19 +: 19] = d1_arr[pi];
            d2_pack[pi*19 +: 19] = d2_arr[pi];
            a_pack [pi*16 +: 16] = a_arr[pi];
            d_pack [pi*21 +: 21] = d_arr[pi];
            r_pack [pi*21 +: 21] = r_arr[pi];
        end
    end

    // ------------------------------------------------------------------
    // U RAM (32 x 280) synchronous read, separate write port.
    // ------------------------------------------------------------------
    reg [8*35-1:0] u_mem [0:31];
    reg            u_re;
    reg [4:0]      u_raddr;
    reg [8*35-1:0] u_rdata;
    reg            u_we;
    reg [4:0]      u_waddr;
    reg [8*35-1:0] u_wdata;

    always @(posedge clk) begin
        if (u_re)
            u_rdata <= u_mem[u_raddr];
    end
    always @(posedge clk) begin
        if (u_we)
            u_mem[u_waddr] <= u_wdata;
    end

    // ------------------------------------------------------------------
    // History and estimate storage.
    // ------------------------------------------------------------------
    reg [8*35-1:0] hist_mem [0:7];
    reg [7:0]      hist_valid;
    reg [1:0]      hist_f_arr [0:7];
    reg            hist_qb_arr [0:7];
    reg [8*21-1:0] est_mem [0:7];
    reg [7:0]      est_valid;
    reg [1:0]      est_f_arr [0:7];

    // ------------------------------------------------------------------
    // Output FIFO (16 deep).
    // ------------------------------------------------------------------
    reg [127:0] fifo_o   [0:FIFO_DEPTH-1];
    reg         fifo_qb  [0:FIFO_DEPTH-1];
    reg [1:0]   fifo_f   [0:FIFO_DEPTH-1];
    reg [2:0]   fifo_row [0:FIFO_DEPTH-1];
    reg [3:0]   fifo_rd, fifo_wr;
    reg [4:0]   fifo_count;
    reg [4:0]   fifo_peak;
    reg [4:0]   corr_inflight;

    assign out_valid = (fifo_count != 5'd0);
    // Mirror only. When the queue is empty, out_valid masks this payload.
    reg [133:0] head;
    assign {out_qb,out_f,out_row,out_o} = head;
    assign fifo_count_o = fifo_count;
    wire fifo_deq = out_valid && out_ready;

    // ------------------------------------------------------------------
    // Group FSM flags.
    // ------------------------------------------------------------------
    reg d_rescale_pending, d_rescale_issued;
    reg inv_req_pending, inv_started, inv_all_seen;
    reg hist_started, hist_active, hist_all_done;
    reg [1:0] hist_f;
    reg [3:0] hist_issue_row;     // 0..8
    reg [3:0] hist_merged_cur;    // 0..8
    reg norm_started, norm_active, norm_done_seen, norm_done_pulse;
    reg [1:0] norm_f;
    reg [3:0] norm_est_issue, norm_corr_issue;
    reg [5:0] norm_corr_total;
    reg [5:0] merged_total;
    reg [31:0] u1_mask, u_merged_mask;

    // Pending U-RAM read data tags (data is in u_rdata).
    reg       pending_valid;
    reg [1:0] pending_kind;
    reg       pending_qb;
    reg [1:0] pending_f;
    reg [2:0] pending_row;

    // ------------------------------------------------------------------
    // Stats/errors.
    // ------------------------------------------------------------------
    reg [15:0] st_hist_writes, st_u1_writes, st_u_merges, st_corr_enq;
    reg [15:0] st_u_overflow, st_d_range, st_u_collision;
    reg [15:0] st_fifo_err, st_est_stale, st_hist_stale, st_seq_err;

    // ------------------------------------------------------------------
    // VPU instance.
    // ------------------------------------------------------------------
    reg              vpu_in_valid;
    reg [1:0]        vpu_in_mode;
    reg              vpu_in_qb;
    reg [1:0]        vpu_in_f;
    reg [2:0]        vpu_in_row;
    reg [8*19-1:0]   vpu_in_d1;
    reg [8*19-1:0]   vpu_in_d2;
    reg [8*16-1:0]   vpu_in_alpha8;
    reg [15:0]       vpu_in_alpha16;
    reg [8*35-1:0]   vpu_in_u;
    reg [20:0]       vpu_in_r;
    reg [8*21-1:0]   vpu_in_q0;
    wire             vpu_in_ready;
    wire             vpu_out_valid;
    wire [1:0]       vpu_out_mode;
    wire             vpu_out_qb;
    wire [1:0]       vpu_out_f;
    wire [2:0]       vpu_out_row;
    wire [8*21-1:0]  vpu_out_d;
    wire [8*35-1:0]  vpu_out_scaled;
    wire [8*21-1:0]  vpu_out_est;
    wire [127:0]     vpu_out_o;
    wire [8*21-1:0]  vpu_dbg_q0;
    wire [8*22-1:0]  vpu_dbg_r0;
    wire [7:0]       vpu_dbg_fixup;
    wire [8*22-1:0]  vpu_dbg_q;
    wire [8*22-1:0]  vpu_dbg_r;
    wire [8*22-1:0]  vpu_dbg_y;
    wire [7:0]       vpu_dbg_sat;
    wire [127:0]     vpu_dbg_o;
    wire [7:0]       vpu_dbg_err;
    wire             vpu_out_range_err;
    wire [31:0]      vpu_st_mul, vpu_st_byp, vpu_st_zero;
    wire [31:0]      vpu_st_b0, vpu_st_b1, vpu_st_b2, vpu_st_b3;

    p3_vpu u_vpu (
        .clk(clk), .rst_n(rst_n),
        .in_valid(vpu_in_valid), .in_ready(vpu_in_ready),
        .in_mode(vpu_in_mode), .in_qb(vpu_in_qb), .in_f(vpu_in_f),
        .in_row(vpu_in_row), .in_d1(vpu_in_d1), .in_d2(vpu_in_d2),
        .in_alpha8(vpu_in_alpha8), .in_alpha16(vpu_in_alpha16),
        .in_u(vpu_in_u), .in_r(vpu_in_r), .in_q0(vpu_in_q0),
        .out_valid(vpu_out_valid), .out_mode(vpu_out_mode),
        .out_qb(vpu_out_qb), .out_f(vpu_out_f), .out_row(vpu_out_row),
        .out_d(vpu_out_d), .out_scaled(vpu_out_scaled),
        .out_est(vpu_out_est), .out_o(vpu_out_o),
        .dbg_q0(vpu_dbg_q0), .dbg_r0(vpu_dbg_r0), .dbg_fixup(vpu_dbg_fixup),
        .dbg_q(vpu_dbg_q), .dbg_r(vpu_dbg_r), .dbg_y(vpu_dbg_y),
        .dbg_sat(vpu_dbg_sat), .dbg_o(vpu_dbg_o), .dbg_err(vpu_dbg_err),
        .out_range_err(vpu_out_range_err),
        .st_mul_lanes(vpu_st_mul), .st_bypass_lanes(vpu_st_byp),
        .st_zero_lanes(vpu_st_zero),
        .st_beats_mode0(vpu_st_b0), .st_beats_mode1(vpu_st_b1),
        .st_beats_mode2(vpu_st_b2), .st_beats_mode3(vpu_st_b3)
    );

    // ------------------------------------------------------------------
    // Dual inverse controller.
    // ------------------------------------------------------------------
    wire inv_start_ready;
    wire inv_start = inv_req_pending && inv_start_ready;
    wire inv_busy;
    wire [7:0] inv_r_valid;
    wire [8*21-1:0] inv_r_out;
    wire inv_dbg_done_valid, inv_dbg_done_qb;
    wire [8*21-1:0] inv_dbg_done_r;
    wire [15:0] inv_tx_count, inv_even_cnt, inv_odd_cnt;

    p3_inverse_dual u_inv (
        .clk(clk), .rst_n(rst_n),
        .start(inv_start), .start_ready(inv_start_ready),
        .qb_in(cur_qb), .d_in(d_pack), .accept_en(1'b1),
        .busy(inv_busy), .r_valid(inv_r_valid), .r_out(inv_r_out),
        .dbg_done_valid(inv_dbg_done_valid), .dbg_done_qb(inv_dbg_done_qb),
        .dbg_done_r(inv_dbg_done_r), .dbg_tx_count(inv_tx_count),
        .dbg_even_out_count(inv_even_cnt), .dbg_odd_out_count(inv_odd_cnt)
    );

    // ------------------------------------------------------------------
    // Job scheduler (read issue + D beat issue + VPU feed).
    // ------------------------------------------------------------------
    wire [5:0] reserved = {1'b0, fifo_count} + {1'b0, corr_inflight};
    wire issue_d = d_rescale_pending && !d_rescale_issued && !pending_valid;

    reg        new_job;
    reg [1:0]  new_job_kind;
    reg [1:0]  new_job_f;
    reg [2:0]  new_job_row;
    // Corrections are only offered after all eight estimates of this f were
    // accepted by the real read-issue handshake, and only when the reservation
    // still has an output slot.
    wire corr_candidate = norm_active && (norm_est_issue == 4'd8) && (norm_corr_issue < 4'd8) &&
                          est_valid[norm_corr_issue[2:0]] &&
                          (est_f_arr[norm_corr_issue[2:0]] == norm_f) &&
                          (reserved < FIFO_DEPTH);
    wire est_candidate  = norm_active && (norm_est_issue < 4'd8);
    wire hist_candidate = hist_active && (hist_issue_row < 4'd8);

    always @* begin
        new_job = 1'b0;
        new_job_kind = J_HIST;
        new_job_f = 2'd0;
        new_job_row = 3'd0;
        if (!issue_d) begin
            if (hist_candidate) begin
                new_job = 1'b1;
                new_job_kind = J_HIST;
                new_job_f = hist_f;
                new_job_row = hist_issue_row[2:0];
            end else if (corr_candidate) begin
                new_job = 1'b1;
                new_job_kind = J_CORR;
                new_job_f = norm_f;
                new_job_row = norm_corr_issue[2:0];
            end else if (est_candidate) begin
                new_job = 1'b1;
                new_job_kind = J_EST;
                new_job_f = norm_f;
                new_job_row = norm_est_issue[2:0];
            end
        end
    end
    wire u_read_issue = new_job && !issue_d;
    always @* begin
        u_re = u_read_issue;
        u_raddr = {new_job_row, new_job_f};
        if (issue_d)
            u_raddr = 5'd0;
    end
    wire corr_issue_fire = u_read_issue && (new_job_kind == J_CORR);
    wire est_issue_fire  = u_read_issue && (new_job_kind == J_EST);
    wire hist_issue_fire = u_read_issue && (new_job_kind == J_HIST);

    // VPU input mux: pending read result has priority; D beat only when no pending.
    wire vpu_out_corr = vpu_out_valid && (vpu_out_mode == M_CORR);
    always @* begin
        vpu_in_valid = 1'b0;
        vpu_in_mode = M_D;
        vpu_in_qb = cur_qb;
        vpu_in_f = 2'd0;
        vpu_in_row = 3'd0;
        vpu_in_d1 = {8*19{1'b0}};
        vpu_in_d2 = {8*19{1'b0}};
        vpu_in_alpha8 = {8*16{1'b0}};
        vpu_in_alpha16 = 16'd0;
        vpu_in_u = {8*35{1'b0}};
        vpu_in_r = 21'd0;
        vpu_in_q0 = {8*21{1'b0}};
        if (pending_valid) begin
            vpu_in_valid = 1'b1;
            vpu_in_qb = pending_qb;
            vpu_in_f = pending_f;
            vpu_in_row = pending_row;
            if (pending_kind == J_HIST) begin
                vpu_in_mode = M_U;
                vpu_in_u = u_rdata;
                vpu_in_alpha16 = a_arr[pending_row];
            end else if (pending_kind == J_EST) begin
                vpu_in_mode = M_EST;
                vpu_in_u = u_rdata;
                vpu_in_r = r_arr[pending_row];
            end else begin
                vpu_in_mode = M_CORR;
                vpu_in_u = u_rdata;
                vpu_in_r = d_arr[pending_row];
                vpu_in_q0 = est_mem[pending_row];
            end
        end else if (issue_d) begin
            vpu_in_valid = 1'b1;
            vpu_in_mode = M_D;
            vpu_in_qb = cur_qb;
            vpu_in_f = 2'd0;
            vpu_in_row = 3'd0;
            vpu_in_d1 = d1_pack;
            vpu_in_d2 = d2_pack;
            vpu_in_alpha8 = a_pack;
        end
    end

    // ------------------------------------------------------------------
    // PV row handling / U RAM write port.
    // ------------------------------------------------------------------
    wire pv_hist_ok = hist_valid[pv_row] &&
                      (hist_f_arr[pv_row] == pv_f) &&
                      (hist_qb_arr[pv_row] == pv_qb);
    assign pv_ready = (pv_kb == 1'b0) ? 1'b1 : pv_hist_ok;
    wire pv_fire = pv_valid && pv_ready;

    reg [8*35-1:0] pv_merge_u;
    reg            pv_overflow;
    reg [35:0]     sum36;
    integer         pj, jw;
    always @* begin
        pv_merge_u = {8*35{1'b0}};
        pv_overflow = 1'b0;
        sum36 = 36'd0;
        for (pj = 0; pj < 8; pj = pj + 1) begin
            sum36 = {1'b0, hist_mem[pv_row][pj*35 +: 35]} +
                    {1'b0, pv_data[pj*37 +: 35]};
            if (sum36[35] || (pv_data[pj*37+36] || pv_data[pj*37+35]))
                pv_overflow = 1'b1;
            pv_merge_u[pj*35 +: 35] = sum36[34:0];
        end
    end

    always @* begin
        u_we = 1'b0;
        u_waddr = 5'd0;
        u_wdata = {8*35{1'b0}};
        if (pv_fire) begin
            u_we = 1'b1;
            u_waddr = {pv_row, pv_f};
            if (pv_kb == 1'b0) begin
                u_wdata = {8*35{1'b0}};
                for (jw = 0; jw < 8; jw = jw + 1)
                    u_wdata[jw*35 +: 35] = pv_data[jw*37 +: 35];
            end else begin
                u_wdata = pv_merge_u;
            end
        end
    end

    // ------------------------------------------------------------------
    // Status outputs.
    // ------------------------------------------------------------------
    assign norm_done_seen_o = norm_done_seen;
    assign inv_busy_o = inv_busy;
    assign grp_idle_o = norm_done_seen && (fifo_count == 5'd0) &&
                        (corr_inflight == 5'd0) && !norm_active &&
                        !hist_active && !pending_valid && !inv_busy &&
                        !d_rescale_pending && !vpu_out_valid;
    assign dbg_fifo_peak = fifo_peak;
    assign dbg_vpu_mul_lanes = vpu_st_mul;
    assign dbg_vpu_bypass_lanes = vpu_st_byp;
    assign dbg_vpu_zero_lanes = vpu_st_zero;
    assign dbg_vpu_beats_mode0 = vpu_st_b0;
    assign dbg_vpu_beats_mode1 = vpu_st_b1;
    assign dbg_vpu_beats_mode2 = vpu_st_b2;
    assign dbg_vpu_beats_mode3 = vpu_st_b3;
    assign dbg_hist_writes = st_hist_writes;
    assign dbg_u1_writes = st_u1_writes;
    assign dbg_u_merges = st_u_merges;
    assign dbg_corr_enq = st_corr_enq;
    assign dbg_err_u_overflow = st_u_overflow;
    assign dbg_err_d_range = st_d_range;
    assign dbg_err_u_collision = st_u_collision;
    assign dbg_err_fifo = st_fifo_err;
    assign dbg_err_est_stale = st_est_stale;
    assign dbg_err_hist_stale = st_hist_stale;
    assign dbg_err_seq = st_seq_err;
    assign dbg_inv_tx_count = inv_tx_count;
    assign dbg_inv_even_out = inv_even_cnt;
    assign dbg_inv_odd_out = inv_odd_cnt;
    assign dbg_inv_r_valid = inv_r_valid;

    // ------------------------------------------------------------------
    // Main sequential logic.
    // ------------------------------------------------------------------
    integer di;
    reg [8*35-1:0] merged_pack;
    reg [8*21-1:0] inv_pack_tmp;
    wire [3:0] next_rd = fifo_rd + 4'd1;
    wire push_head = vpu_out_corr && (fifo_count < FIFO_DEPTH_5);
    always @(posedge clk) begin
        if (rst_n && !grp_start) begin
            if (fifo_deq && fifo_count > 1)
                head <= {fifo_qb[next_rd],fifo_f[next_rd],fifo_row[next_rd],fifo_o[next_rd]};
            else if (push_head && (fifo_count == 0 || (fifo_count == 1 && fifo_deq)))
                head <= {vpu_out_qb,vpu_out_f,vpu_out_row,vpu_out_o};
        end
    end
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cur_qb <= 1'b0;
            d1_set <= 8'd0; d2_set <= 8'd0;
            for (di = 0; di < 8; di = di + 1) begin
                d1_arr[di] <= 19'd0; d2_arr[di] <= 19'd0; a_arr[di] <= 16'd0;
                d_arr[di] <= 21'd0; r_arr[di] <= 21'd0;
                hist_mem[di] <= {8*35{1'b0}};
                hist_f_arr[di] <= 2'd0; hist_qb_arr[di] <= 1'b0;
                est_mem[di] <= {8*21{1'b0}}; est_f_arr[di] <= 2'd0;
            end
            hist_valid <= 8'd0; est_valid <= 8'd0;
            fifo_rd <= 4'd0; fifo_wr <= 4'd0; fifo_count <= 5'd0; fifo_peak <= 5'd0;
            corr_inflight <= 5'd0;
            d_rescale_pending <= 1'b0; d_rescale_issued <= 1'b0;
            inv_req_pending <= 1'b0; inv_started <= 1'b0; inv_all_seen <= 1'b0;
            hist_started <= 1'b0; hist_active <= 1'b0; hist_all_done <= 1'b0;
            hist_f <= 2'd0; hist_issue_row <= 4'd0; hist_merged_cur <= 4'd0;
            norm_started <= 1'b0; norm_active <= 1'b0; norm_done_seen <= 1'b0;
            norm_done_pulse <= 1'b0;
            norm_corr_total <= 6'd0; norm_f <= 2'd0; norm_est_issue <= 4'd0; norm_corr_issue <= 4'd0;
            merged_total <= 6'd0; u1_mask <= 32'd0; u_merged_mask <= 32'd0;
            pending_valid <= 1'b0; pending_kind <= J_HIST;
            pending_qb <= 1'b0; pending_f <= 2'd0; pending_row <= 3'd0;
            st_hist_writes <= 16'd0; st_u1_writes <= 16'd0;
            st_u_merges <= 16'd0; st_corr_enq <= 16'd0;
            st_u_overflow <= 16'd0; st_d_range <= 16'd0;
            st_u_collision <= 16'd0; st_fifo_err <= 16'd0;
            st_est_stale <= 16'd0; st_hist_stale <= 16'd0; st_seq_err <= 16'd0;
            ev_d_valid <= 1'b0; ev_d_qb <= 1'b0; ev_d_data <= {8*21{1'b0}};
            ev_inv_valid <= 1'b0; ev_inv_qb <= 1'b0; ev_inv_r <= {8*21{1'b0}};
            ev_merge_valid <= 1'b0; ev_merge_qb <= 1'b0; ev_merge_f <= 2'd0;
            ev_merge_row <= 3'd0; ev_merge_u <= {8*35{1'b0}};
            ev_corr_valid <= 1'b0; ev_corr_qb <= 1'b0; ev_corr_f <= 2'd0;
            ev_corr_row <= 3'd0; ev_corr_q0 <= {8*21{1'b0}};
            ev_corr_r0 <= {8*22{1'b0}}; ev_corr_fixup <= 8'd0;
            ev_corr_q <= {8*22{1'b0}}; ev_corr_r <= {8*22{1'b0}};
            ev_corr_y <= {8*22{1'b0}}; ev_corr_sat <= 8'd0;
            ev_corr_o <= 128'd0; ev_corr_err <= 8'd0;
        end else begin
            // One-cycle event pulses
            ev_d_valid <= 1'b0;
            ev_inv_valid <= 1'b0;
            ev_merge_valid <= 1'b0;
            ev_corr_valid <= 1'b0;
            norm_done_pulse <= 1'b0;

            // U RAM collision monitor (read address issued vs write address)
            if (u_re && u_we && (u_raddr == u_waddr))
                st_u_collision <= st_u_collision + 16'd1;

            // ---------------- group start ----------------
            if (grp_start) begin
                cur_qb <= grp_qb;
                d1_set <= 8'd0; d2_set <= 8'd0;
                hist_valid <= 8'd0; est_valid <= 8'd0;
                d_rescale_pending <= 1'b0; d_rescale_issued <= 1'b0;
                inv_req_pending <= 1'b0; inv_started <= 1'b0; inv_all_seen <= 1'b0;
                hist_started <= 1'b0; hist_active <= 1'b0; hist_all_done <= 1'b0;
                hist_f <= 2'd0; hist_issue_row <= 4'd0; hist_merged_cur <= 4'd0;
                norm_started <= 1'b0; norm_active <= 1'b0; norm_done_seen <= 1'b0;
                norm_corr_total <= 6'd0; norm_f <= 2'd0; norm_est_issue <= 4'd0; norm_corr_issue <= 4'd0;
                merged_total <= 6'd0;
                u1_mask <= 32'd0; u_merged_mask <= 32'd0;
                pending_valid <= 1'b0;
                corr_inflight <= 5'd0;
                if (fifo_count != 5'd0) st_fifo_err <= st_fifo_err + 16'd1;
                fifo_rd <= 4'd0; fifo_wr <= 4'd0; fifo_count <= 5'd0;
            end else begin
                // ---------------- softmax commits ----------------
                if (sm_valid) begin
                    if (sm_kb == 1'b0) begin
                        d1_arr[sm_row] <= sm_dblock;
                        d1_set[sm_row] <= 1'b1;
                    end else begin
                        d2_arr[sm_row] <= sm_dblock;
                        a_arr[sm_row] <= sm_alpha;
                        d2_set[sm_row] <= 1'b1;
                        if ((d2_set | (8'h01 << sm_row)) == 8'hff)
                            d_rescale_pending <= 1'b1;
                    end
                end

                // ---------------- D_RESCALE beat issue ----------------
                if (issue_d) begin
                    d_rescale_pending <= 1'b0;
                    d_rescale_issued <= 1'b1;
                end

                // ---------------- read pipeline / job issue ----------------
                if (u_read_issue) begin
                    pending_valid <= 1'b1;
                    pending_kind <= new_job_kind;
                    pending_qb <= cur_qb;
                    pending_f <= new_job_f;
                    pending_row <= new_job_row;
                    if (new_job_kind == J_HIST) begin
                        hist_issue_row <= hist_issue_row + 4'd1;
                    end else if (new_job_kind == J_EST) begin
                        norm_est_issue <= norm_est_issue + 4'd1;
                    end else begin
                        norm_corr_issue <= norm_corr_issue + 4'd1;
                    end
                end else begin
                    pending_valid <= 1'b0;
                end

                // ---------------- history start/advance ----------------
                if (!hist_started && d_rescale_issued && (&u1_mask)) begin
                    hist_started <= 1'b1;
                    hist_active <= 1'b1;
                    hist_f <= 2'd0;
                    hist_issue_row <= 4'd0;
                    hist_merged_cur <= 4'd0;
                end
                if (hist_active && (hist_issue_row == 4'd8) &&
                    (hist_merged_cur == 4'd8) &&
                    !(pending_valid && (pending_kind == J_HIST))) begin
                    if (hist_f == 2'd3) begin
                        hist_active <= 1'b0;
                        hist_all_done <= 1'b1;
                    end else begin
                        hist_f <= hist_f + 2'd1;
                        hist_issue_row <= 4'd0;
                        hist_merged_cur <= 4'd0;
                    end
                end

                // ---------------- VPU outputs ----------------
                if (vpu_out_valid) begin
                    case (vpu_out_mode)
                        M_D: begin
                            for (di = 0; di < 8; di = di + 1)
                                d_arr[di] <= vpu_out_d[di*21 +: 21];
                            inv_req_pending <= 1'b1;
                            ev_d_valid <= 1'b1;
                            ev_d_qb <= vpu_out_qb;
                            ev_d_data <= vpu_out_d;
                            if (vpu_out_range_err)
                                st_d_range <= st_d_range + 16'd1;
                        end
                        M_U: begin
                            if (hist_valid[vpu_out_row])
                                st_hist_stale <= st_hist_stale + 16'd1;
                            hist_mem[vpu_out_row] <= vpu_out_scaled;
                            hist_f_arr[vpu_out_row] <= vpu_out_f;
                            hist_qb_arr[vpu_out_row] <= vpu_out_qb;
                            hist_valid[vpu_out_row] <= 1'b1;
                            st_hist_writes <= st_hist_writes + 16'd1;
                        end
                        M_EST: begin
                            if (est_valid[vpu_out_row])
                                st_est_stale <= st_est_stale + 16'd1;
                            est_mem[vpu_out_row] <= vpu_out_est;
                            est_f_arr[vpu_out_row] <= vpu_out_f;
                            est_valid[vpu_out_row] <= 1'b1;
                        end
                        M_CORR: begin
                            if (fifo_count >= FIFO_DEPTH)
                                st_fifo_err <= st_fifo_err + 16'd1;
                            else begin
                                fifo_o[fifo_wr] <= vpu_out_o;
                                fifo_qb[fifo_wr] <= vpu_out_qb;
                                fifo_f[fifo_wr] <= vpu_out_f;
                                fifo_row[fifo_wr] <= vpu_out_row;
                                fifo_wr <= fifo_wr + 4'd1;
                            end
                            // Release only the estimate row with the matching tag;
                            // never clear a newer estimate belonging to another f.
                            if (est_valid[vpu_out_row] && (est_f_arr[vpu_out_row] == vpu_out_f))
                                est_valid[vpu_out_row] <= 1'b0;
                            else
                                st_est_stale <= st_est_stale + 16'd1;
                            norm_corr_total <= norm_corr_total + 6'd1;
                            st_corr_enq <= st_corr_enq + 16'd1;
                            ev_corr_valid <= 1'b1;
                            ev_corr_qb <= vpu_out_qb;
                            ev_corr_f <= vpu_out_f;
                            ev_corr_row <= vpu_out_row;
                            ev_corr_q0 <= vpu_dbg_q0;
                            ev_corr_r0 <= vpu_dbg_r0;
                            ev_corr_fixup <= vpu_dbg_fixup;
                            ev_corr_q <= vpu_dbg_q;
                            ev_corr_r <= vpu_dbg_r;
                            ev_corr_y <= vpu_dbg_y;
                            ev_corr_sat <= vpu_dbg_sat;
                            ev_corr_o <= vpu_dbg_o;
                            ev_corr_err <= vpu_dbg_err;
                            if (norm_corr_total == 6'd31) begin
                                norm_done_seen <= 1'b1;
                                norm_done_pulse <= 1'b1;
                                norm_active <= 1'b0;
                            end
                        end
                        default: ;
                    endcase
                end

                // ---------------- inverse start / completion ----------------
                if (inv_start) begin
                    inv_req_pending <= 1'b0;
                    inv_started <= 1'b1;
                end
                if (inv_started && (inv_r_valid == 8'hff) && !inv_all_seen) begin
                    for (di = 0; di < 8; di = di + 1)
                        r_arr[di] <= inv_r_out[di*21 +: 21];
                    inv_all_seen <= 1'b1;
                    ev_inv_valid <= 1'b1;
                    ev_inv_qb <= cur_qb;
                    ev_inv_r <= inv_r_out;
                end

                // ---------------- PV rows ----------------
                if (pv_fire) begin
                    if (pv_kb == 1'b0) begin
                        if (u1_mask[{pv_row, pv_f}])
                            st_seq_err <= st_seq_err + 16'd1;
                        u1_mask[{pv_row, pv_f}] <= 1'b1;
                        st_u1_writes <= st_u1_writes + 16'd1;
                    end else begin
                        if (!hist_valid[pv_row] ||
                            hist_f_arr[pv_row] != pv_f ||
                            hist_qb_arr[pv_row] != pv_qb)
                            st_seq_err <= st_seq_err + 16'd1;
                        if (u_merged_mask[{pv_row, pv_f}])
                            st_seq_err <= st_seq_err + 16'd1;
                        u_merged_mask[{pv_row, pv_f}] <= 1'b1;
                        if (pv_overflow)
                            st_u_overflow <= st_u_overflow + 16'd1;
                        hist_valid[pv_row] <= 1'b0;
                        if (pv_f == hist_f)
                            hist_merged_cur <= hist_merged_cur + 4'd1;
                        else
                            st_seq_err <= st_seq_err + 16'd1;
                        merged_total <= merged_total + 6'd1;
                        st_u_merges <= st_u_merges + 16'd1;
                        ev_merge_valid <= 1'b1;
                        ev_merge_qb <= pv_qb;
                        ev_merge_f <= pv_f;
                        ev_merge_row <= pv_row;
                        ev_merge_u <= pv_merge_u;
                    end
                end

                // ---------------- normalization start ----------------
                if (!norm_started && (merged_total == 6'd32) &&
                    inv_all_seen && !hist_active) begin
                    norm_started <= 1'b1;
                    norm_active <= 1'b1;
                    norm_f <= 2'd0;
                    norm_est_issue <= 4'd0;
                    norm_corr_issue <= 4'd0;
                    est_valid <= 8'd0;
                end

                // Advance the issuer after the 8th correction reservation.
                // The in-order result stream carries its own f and row.
                // Keep est_valid per row until its old CORR actually returns.
                if (corr_issue_fire && norm_corr_issue == 4'd7 && norm_f != 2'd3) begin
                    norm_f <= norm_f + 2'd1;
                    norm_est_issue <= 4'd0;
                    norm_corr_issue <= 4'd0;
                end

                // ---------------- FIFO pointers/count ----------------
                if (vpu_out_corr && (fifo_count < FIFO_DEPTH)) begin
                    // fifo_wr already advanced in M_CORR handler
                end
                if (fifo_deq)
                    fifo_rd <= fifo_rd + 4'd1;
                case ({vpu_out_corr && (fifo_count < FIFO_DEPTH), fifo_deq})
                    2'b10: fifo_count <= fifo_count + 5'd1;
                    2'b01: fifo_count <= fifo_count - 5'd1;
                    default: fifo_count <= fifo_count;
                endcase
                if (({1'b0, fifo_count} + ((vpu_out_corr && !fifo_deq && (fifo_count < FIFO_DEPTH)) ? 6'd1 : 6'd0)) > {1'b0, fifo_peak})
                    fifo_peak <= fifo_count + ((vpu_out_corr && !fifo_deq && (fifo_count < FIFO_DEPTH)) ? 5'd1 : 5'd0);

                // ---------------- corr_inflight delta ----------------
                case ({corr_issue_fire, vpu_out_corr})
                    2'b10: corr_inflight <= corr_inflight + 5'd1;
                    2'b01: corr_inflight <= corr_inflight - 5'd1;
                    default: corr_inflight <= corr_inflight;
                endcase
            end
        end
    end

`ifndef SYNTHESIS
    // Formal protocol invariants (simulation/build checks; no hardware cost).
    always @(posedge clk) begin
        if (rst_n) begin
            if ({1'b0, fifo_count} + {1'b0, corr_inflight} > 6'd16)
                $error("p3_backend: reserved %0d exceeds FIFO_DEPTH", fifo_count + corr_inflight);
            if (fifo_count > 5'd16)
                $error("p3_backend: fifo_count %0d exceeds depth", fifo_count);
            if (corr_issue_fire && !(norm_active && (norm_est_issue == 4'd8) &&
                (norm_corr_issue < 4'd8) && est_valid[norm_corr_issue[2:0]] &&
                (est_f_arr[norm_corr_issue[2:0]] == norm_f)))
                $error("p3_backend: corr_issue_fire without matching estimate/tag");
            if (corr_issue_fire && (reserved >= 6'd16))
                $error("p3_backend: correction accepted without FIFO reservation");
            if (norm_done_seen && (norm_corr_total != 6'd32))
                $error("p3_backend: normalization done before 32 corrected vectors");
            if (vpu_out_corr && (fifo_count >= 5'd16))
                $error("p3_backend: corrected result enqueued into full FIFO");
            if (pending_valid && !vpu_in_ready)
                $error("p3_backend: pending U read result not consumed exactly once");
        end
    end
`endif
endmodule
