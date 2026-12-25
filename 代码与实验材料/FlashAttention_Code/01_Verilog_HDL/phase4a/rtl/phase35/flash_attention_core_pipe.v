`timescale 1ns/1ps
// Phase-3 whole-machine core controller.
// Integrates the Phase-2 loader, P cache, systolic array, softmax frontend
// and the Phase-3 backend with the external 8-port SRAM bus.
module flash_attention_core #(
    parameter EXP_MODE = 0,
    parameter ENABLE_PREFETCH = 1,
    parameter ENABLE_CROSS_Q = 1
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             start,
    output reg              busy,
    output reg              done,
    input  wire [10:0]      q_base_addr,
    input  wire [10:0]      k_base_addr,
    input  wire [10:0]      v_base_addr,
    input  wire [10:0]      out_base_addr,
    output wire             sram_wr_mode,
    output wire [7:0]       sram_en,
    output wire [87:0]      sram_addr,
    output wire [127:0]     sram_wdata,
    input  wire [127:0]     sram_rdata,
    input  wire             stress_en,

    // Debug / telemetry
    output wire [31:0]      dbg_cycles,
    output wire [31:0]      dbg_done_cycle,
    output wire [31:0]      dbg_first_write_cycle,
    output wire [31:0]      dbg_last_write_cycle,
    output wire [15:0]      dbg_read_q,
    output wire [15:0]      dbg_read_k,
    output wire [15:0]      dbg_read_v,
    output wire [15:0]      dbg_writes,
    output wire [15:0]      dbg_unique_words,
    output wire [15:0]      dbg_mac,
    output wire [15:0]      dbg_writes_qb0,
    output wire [15:0]      dbg_writes_qb1,
    output wire [15:0]      dbg_arb_conflict_cycles,
    output wire [15:0]      dbg_arb_max_read_block,
    output wire [15:0]      dbg_first_conflict_cycle,
    output wire [15:0]      dbg_bank_wait_cycles,
    output wire [15:0]      dbg_write_bp_cycles,
    output wire [15:0]      dbg_prefetch_overlap_cycles,
    output wire [15:0]      dbg_wait_cycles,
    output wire [15:0]      dbg_stress_row_bp_hits,
    output wire [15:0]      dbg_stress_row_bp_cycles,
    output wire [15:0]      dbg_stress_pause_hits,
    output wire [15:0]      dbg_stress_pause_cycles,
    output wire [15:0]      dbg_stress_sm_stall_hits,
    output wire [15:0]      dbg_stress_sm_stall_cycles,
    output wire [15:0]      dbg_stress_k1_delay_hit,
    output wire [15:0]      dbg_stress_k1_delay_cycles,
    output wire [15:0]      dbg_stress_write_hold_hit,
    output wire [15:0]      dbg_stress_write_hold_cycles,
    output wire [15:0]      dbg_stress_cross_delay_hit,
    output wire [15:0]      dbg_stress_cross_delay_cycles,
    output wire [15:0]      dbg_err_core,
    output wire [15:0]      dbg_err_load,
    output wire [15:0]      dbg_err_pc,
    output wire [15:0]      dbg_loader_err_count,
    output wire [15:0]      dbg_pc_err_count,
    output wire [15:0]      dbg_fifo_peak,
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

    // Event pulses for intermediate comparison / monitoring
    output reg              ev_qk_valid,
    output reg              ev_qk_qb,
    output reg              ev_qk_kb,
    output reg  [2:0]       ev_qk_row,
    output reg  [295:0]     ev_qk_data,
    output reg              ev_sm_valid,
    output reg              ev_sm_qb,
    output reg              ev_sm_kb,
    output reg  [2:0]       ev_sm_row,
    output reg  [36:0]      ev_sm_m0,
    output reg  [36:0]      ev_sm_mfinal,
    output reg  [15:0]      ev_sm_alpha,
    output reg              ev_sm_bypass,
    output reg  [18:0]      ev_sm_dblock,
    output reg  [127:0]     ev_sm_p,
    output reg              ev_pv_valid,
    output reg              ev_pv_qb,
    output reg              ev_pv_kb,
    output reg  [1:0]       ev_pv_f,
    output reg  [2:0]       ev_pv_row,
    output reg  [295:0]     ev_pv_data,
    output wire             ev_d_valid,
    output wire             ev_d_qb,
    output wire [8*21-1:0]  ev_d_data,
    output wire             ev_inv_valid,
    output wire             ev_inv_qb,
    output wire [8*21-1:0]  ev_inv_r,
    output wire             ev_merge_valid,
    output wire             ev_merge_qb,
    output wire [1:0]       ev_merge_f,
    output wire [2:0]       ev_merge_row,
    output wire [8*35-1:0]  ev_merge_u,
    output wire             ev_corr_valid,
    output wire             ev_corr_qb,
    output wire [1:0]       ev_corr_f,
    output wire [2:0]       ev_corr_row,
    output wire [8*21-1:0]  ev_corr_q0,
    output wire [8*22-1:0]  ev_corr_r0,
    output wire [7:0]       ev_corr_fixup,
    output wire [8*22-1:0]  ev_corr_q,
    output wire [8*22-1:0]  ev_corr_r,
    output wire [8*22-1:0]  ev_corr_y,
    output wire [7:0]       ev_corr_sat,
    output wire [127:0]     ev_corr_o,
    output wire [7:0]       ev_corr_err
);
    localparam [4:0]
        ST_IDLE = 5'd0,
        ST_CLEAR = 5'd1,
        ST_LSTART = 5'd2,
        ST_GRP_START = 5'd3,
        ST_WAIT_Q = 5'd4,
        ST_WAIT_A = 5'd5,
        ST_QK_CMD = 5'd6,
        ST_QK_STREAM = 5'd7,
        ST_QK_COLLECT = 5'd8,
        ST_QK_FINISH = 5'd9,
        ST_SM_START = 5'd10,
        ST_SM_SEND = 5'd11,
        ST_SM_WAIT = 5'd12,
        ST_SM_FINISH = 5'd13,
        ST_PV_PREP = 5'd14,
        ST_PV_CMD = 5'd15,
        ST_PV_STREAM = 5'd16,
        ST_PV_COLLECT = 5'd17,
        ST_PV_FINISH = 5'd18,
        ST_GROUP_WAIT = 5'd19,
        ST_FINAL_WAIT = 5'd20;

    reg [4:0] state;
    reg start_prev;
    reg [10:0] q_base_r, k_base_r, v_base_r, out_base_r;

    reg qb_cur, kb_cur;
    reg [1:0] pv_f;
    reg [5:0] h_cnt;
    reg [3:0] row_cnt;
    reg [2:0] sm_commit_row;
    reg [2:0] qf_step;
    reg [2:0] pv_prep_step;
    reg [2:0] pv_finish_step;
    reg [15:0] row_cnt16;
    reg [295:0] score_buf [0:7];

    // Per-run/per-group misc flags
    reg [31:0] cycle_cnt;
    reg [31:0] done_cycle_r, first_write_cycle_r, last_write_cycle_r;
    reg [15:0] read_q_cnt, read_k_cnt, read_v_cnt;
    reg [15:0] write_cnt, unique_cnt, mac_cnt;
    reg [15:0] wr_qb0_cnt, wr_qb1_cnt;
    reg [511:0] seen_words;
    reg [15:0] err_core, err_load, err_pc;
    reg [31:0] ld_err_seen, pc_err_seen;
    reg [9:0] ld_pending, ld_ever;
    reg [7:0] ld_err_code_seen;
    reg [4:0] pc_err_code_seen;
    reg cross_req_armed;
    reg [15:0] cross_wait_timer;
    reg [15:0] first_conflict_r, conflict_cycles_r, max_read_block_r, conflict_run_r;
    reg [15:0] bank_wait_cycles_r, write_bp_cycles_r, prefetch_overlap_r, wait_cycles_r;

    // Stress
    reg [2:0] stress_pause_cnt;
    reg stress_pause_done;
    reg [15:0] stress_pause_hits_r, stress_pause_cycles_r;
    reg [2:0] stress_row_cnt;
    reg stress_row_done;
    reg [15:0] stress_row_hits_r, stress_row_cycles_r;
    reg [1:0] stress_sm_cnt;
    reg stress_sm_done;
    reg [15:0] stress_sm_hits_r, stress_sm_cycles_r;
    reg k1_timer_armed;
    reg [15:0] stress_k1_timer;
    reg [15:0] stress_k1_hit_r, stress_k1_cycles_r;
    reg stress_wh_released;
    reg [15:0] stress_wh_hit_r, stress_wh_cycles_r;
    reg [15:0] stress_cross_hit_r, stress_cross_cycles_r;
    // Transaction-level block softmax issue counters (valid batches, no bubbles).
    reg [15:0] sm_go_total_r, sm_alpha_total_r, sm_p_total_r;
    reg [15:0] sm_grp0_exp_r, sm_grp0_p_r;
    wire [15:0] sm_dbg_go, sm_dbg_exp, sm_dbg_alpha, sm_dbg_p, sm_dbg_valid;
    reg [15:0] sm_grp1_exp_r, sm_grp1_p_r;

    // ------------------------------------------------------------------
    // Core internal reset pulse for submodules during ST_CLEAR.
    // ------------------------------------------------------------------
    wire sub_rst_n = rst_n & ~(state == ST_CLEAR);
    wire sm_soft_rst = (state == ST_GRP_START) && (qb_cur == 1'b1);
    wire sm_rst_n = sub_rst_n & ~sm_soft_rst;

    // ------------------------------------------------------------------
    // Loader.
    // ------------------------------------------------------------------
    wire [7:0]  loader_ext_en;
    wire [87:0] loader_ext_addr;
    wire        loader_ext_stall;
    wire        loader_load_ready;
    wire        loader_load_valid;
    wire [1:0]  loader_load_kind;
    wire        loader_load_blk;
    wire        loader_load_done_valid;
    wire [1:0]  loader_load_done_kind;
    wire        loader_load_done_blk;
    wire        loader_use_valid, loader_rel_valid;
    wire [1:0]  loader_use_kind, loader_rel_kind;
    wire        loader_use_blk, loader_rel_blk;
    wire        loader_use_ready, loader_rel_ready;
    wire        q_rd_req, a_rd_req, b_rd_req;
    wire [4:0]  q_rd_row, a_rd_row, b_rd_row;
    wire        q_rd_tag, a_rd_tag, b_rd_tag;
    wire [127:0] q_rd_data, a_rd_data, b_rd_data;
    wire        q_rd_ok, a_rd_ok, b_rd_ok;
    wire [1:0]  loader_q_state, loader_a_state, loader_b_state;
    wire        loader_q_tag, loader_a_tag, loader_b_tag;
    wire        loader_loading;
    wire [1:0]  loader_load_kind_r;
    wire        loader_load_blk_r;
    wire [4:0]  loader_beat_r;
    wire [15:0] loader_total_beats;
    wire [7:0]  loader_done_count;
    wire [15:0] loader_stall_cycles;
    wire [15:0] loader_use_count, loader_rel_count;
    wire        loader_cfg_pf;
    wire        loader_err_valid;
    wire [4:0]  loader_err_code;
    wire [1:0]  loader_err_kind;
    wire        loader_err_tag;
    wire [4:0]  loader_err_row;
    wire [7:0]  loader_err_count;
    wire        loader_start = (state == ST_LSTART);
    reg         loader_err_clear;

    phase2_loader #(
        .ADDR_W(11), .DEPTH(2048), .ENABLE_PREFETCH(ENABLE_PREFETCH)
    ) u_loader (
        .clk(clk), .rst_n(sub_rst_n),
        .start(loader_start),
        .q_base_addr(q_base_r), .k_base_addr(k_base_r), .v_base_addr(v_base_r),
        .ext_en(loader_ext_en), .ext_addr(loader_ext_addr),
        .ext_rdata(sram_rdata), .ext_stall(loader_ext_stall),
        .load_valid(loader_load_valid), .load_ready(loader_load_ready),
        .load_kind(loader_load_kind), .load_blk(loader_load_blk),
        .load_done_valid(loader_load_done_valid),
        .load_done_kind(loader_load_done_kind), .load_done_blk(loader_load_done_blk),
        .use_valid(loader_use_valid), .use_ready(loader_use_ready),
        .use_kind(loader_use_kind), .use_blk(loader_use_blk),
        .rel_valid(loader_rel_valid), .rel_ready(loader_rel_ready),
        .rel_kind(loader_rel_kind), .rel_blk(loader_rel_blk),
        .q_rd_req(q_rd_req), .q_rd_row(q_rd_row), .q_rd_tag(q_rd_tag),
        .q_rd_data(q_rd_data), .q_rd_ok(q_rd_ok),
        .a_rd_req(a_rd_req), .a_rd_row(a_rd_row), .a_rd_tag(a_rd_tag),
        .a_rd_data(a_rd_data), .a_rd_ok(a_rd_ok),
        .b_rd_req(b_rd_req), .b_rd_row(b_rd_row), .b_rd_tag(b_rd_tag),
        .b_rd_data(b_rd_data), .b_rd_ok(b_rd_ok),
        .q_state(loader_q_state), .q_tag(loader_q_tag),
        .a_state(loader_a_state), .a_tag(loader_a_tag),
        .b_state(loader_b_state), .b_tag(loader_b_tag),
        .loading(loader_loading), .load_kind_r(loader_load_kind_r),
        .load_blk_r(loader_load_blk_r), .beat_r(loader_beat_r),
        .dbg_total_beats(loader_total_beats), .dbg_done_count(loader_done_count),
        .dbg_stall_cycles(loader_stall_cycles), .dbg_use_count(loader_use_count),
        .dbg_rel_count(loader_rel_count), .cfg_prefetch_en(loader_cfg_pf),
        .err_valid(loader_err_valid), .err_code(loader_err_code),
        .err_kind(loader_err_kind), .err_tag(loader_err_tag),
        .err_row(loader_err_row), .err_count(loader_err_count),
        .err_clear(loader_err_clear)
    );

    // ------------------------------------------------------------------
    // P cache.
    // ------------------------------------------------------------------
    wire        pc_fill_start_valid, pc_fill_start_ready;
    wire [1:0]  pc_fill_tag;
    wire        pc_wr_valid, pc_wr_ready;
    wire [2:0]  pc_wr_row;
    wire [127:0] pc_wr_data;
    wire        pc_use_valid, pc_use_ready, pc_rel_valid, pc_rel_ready;
    wire [1:0]  pc_use_tag, pc_rel_tag;
    wire        pc_rd_req, pc_rd_ok;
    wire [2:0]  pc_rd_col;
    wire [1:0]  pc_rd_tag;
    wire [127:0] pc_rd_data;
    wire [1:0]  pc_state, pc_tag;
    wire [7:0]  pc_row_valid;
    wire [7:0]  pc_dbg_wr_count, pc_dbg_fill_count;
    wire [15:0] pc_dbg_use_count, pc_dbg_rel_count, pc_dbg_rd_count;
    wire        pc_err_valid;
    wire [4:0]  pc_err_code;
    wire [1:0]  pc_err_tag;
    wire [2:0]  pc_err_row;
    wire [7:0]  pc_err_count;
    reg         pc_err_clear;

    p_cache u_pcache (
        .clk(clk), .rst_n(sub_rst_n),
        .fill_start_valid(pc_fill_start_valid), .fill_start_ready(pc_fill_start_ready),
        .fill_tag(pc_fill_tag),
        .wr_valid(pc_wr_valid), .wr_ready(pc_wr_ready),
        .wr_row(pc_wr_row), .wr_data(pc_wr_data),
        .use_valid(pc_use_valid), .use_ready(pc_use_ready), .use_tag(pc_use_tag),
        .rel_valid(pc_rel_valid), .rel_ready(pc_rel_ready), .rel_tag(pc_rel_tag),
        .rd_req(pc_rd_req), .rd_col(pc_rd_col), .rd_tag(pc_rd_tag),
        .rd_data(pc_rd_data), .rd_ok(pc_rd_ok),
        .p_state(pc_state), .p_tag(pc_tag), .p_row_valid(pc_row_valid),
        .dbg_wr_count(pc_dbg_wr_count), .dbg_fill_count(pc_dbg_fill_count),
        .dbg_use_count(pc_dbg_use_count), .dbg_rel_count(pc_dbg_rel_count),
        .dbg_rd_count(pc_dbg_rd_count),
        .err_valid(pc_err_valid), .err_code(pc_err_code), .err_tag(pc_err_tag),
        .err_row(pc_err_row), .err_count(pc_err_count), .err_clear(pc_err_clear)
    );

    // ------------------------------------------------------------------
    // Softmax engine (block-level start/ready; no per-row issue alias).
    // ------------------------------------------------------------------
    wire         sm_start, sm_go, sm_ready;
    wire         sm_out_valid, sm_out_ready;
    wire [2:0]   sm_out_row_idx;
    wire         sm_out_q_id, sm_out_kv_id;
    wire [36:0]  sm_out_m0, sm_out_m_final;
    wire [15:0]  sm_out_alpha;
    wire         sm_out_bypass;
    wire [18:0]  sm_out_d_block;
    wire [127:0] sm_out_p;


    // ------------------------------------------------------------------
    // Systolic array.
    // ------------------------------------------------------------------
    reg         array_cmd_valid;
    reg         array_cmd_op;
    reg         array_cmd_q_id, array_cmd_kv_id;
    reg  [1:0]  array_cmd_f;
    wire        array_cmd_ready;
    wire        array_in_valid, array_in_ready;
    wire [127:0] array_in_a_vec, array_in_b_vec;
    wire        array_row_valid, array_row_ready;
    wire [2:0]  array_row_index;
    wire [295:0] array_row_data;
    wire        array_out_op, array_out_q_id, array_out_kv_id;
    wire [1:0]  array_out_f;
    wire        array_busy;
    wire [15:0] array_dbg_run_cycles;
    wire [5:0]  array_dbg_inputs_accepted;
    wire [383:0] array_dbg_mac_counts;
    reg         array_pause;

    systolic_array u_array (
        .clk(clk), .rst_n(sub_rst_n), .pause(array_pause),
        .cmd_valid(array_cmd_valid), .cmd_ready(array_cmd_ready),
        .cmd_op(array_cmd_op), .cmd_q_id(array_cmd_q_id),
        .cmd_kv_id(array_cmd_kv_id), .cmd_f(array_cmd_f),
        .in_valid(array_in_valid), .in_ready(array_in_ready),
        .in_a_vec(array_in_a_vec), .in_b_vec(array_in_b_vec),
        .row_valid(array_row_valid), .row_ready(array_row_ready),
        .row_index(array_row_index), .row_data(array_row_data),
        .out_op(array_out_op), .out_q_id(array_out_q_id),
        .out_kv_id(array_out_kv_id), .out_f(array_out_f),
        .busy(array_busy), .dbg_run_cycles(array_dbg_run_cycles),
        .dbg_inputs_accepted(array_dbg_inputs_accepted),
        .dbg_mac_counts(array_dbg_mac_counts)
    );

    // ------------------------------------------------------------------
    // Backend.
    // ------------------------------------------------------------------
    wire backend_grp_start = (state == ST_GRP_START);
    wire backend_sm_valid;
    wire backend_pv_valid;
    wire backend_pv_ready;
    wire backend_out_valid, backend_out_ready;
    wire backend_out_qb;
    wire [1:0] backend_out_f;
    wire [2:0] backend_out_row;
    wire [127:0] backend_out_o;
    wire [4:0] backend_fifo_count;
    wire backend_norm_done_seen;
    wire backend_grp_idle;
    wire backend_inv_busy;
    wire [4:0] be_fifo_peak;
    wire [31:0] be_vpu_mul, be_vpu_byp, be_vpu_zero;
    wire [31:0] be_vpu_b0, be_vpu_b1, be_vpu_b2, be_vpu_b3;
    wire [15:0] be_hist_writes, be_u1_writes, be_u_merges, be_corr_enq;
    wire [15:0] be_err_u_ov, be_err_d_range, be_err_u_coll, be_err_fifo, be_err_est, be_err_hist, be_err_seq;
    wire [15:0] be_inv_tx, be_inv_even, be_inv_odd;
    wire [7:0] be_inv_rvalid;
    wire be_ev_d_valid, be_ev_d_qb;
    wire [8*21-1:0] be_ev_d_data;
    wire be_ev_inv_valid, be_ev_inv_qb;
    wire [8*21-1:0] be_ev_inv_r;
    wire be_ev_merge_valid, be_ev_merge_qb;
    wire [1:0] be_ev_merge_f;
    wire [2:0] be_ev_merge_row;
    wire [8*35-1:0] be_ev_merge_u;
    wire be_ev_corr_valid, be_ev_corr_qb;
    wire [1:0] be_ev_corr_f;
    wire [2:0] be_ev_corr_row;
    wire [8*21-1:0] be_ev_corr_q0;
    wire [8*22-1:0] be_ev_corr_r0;
    wire [7:0] be_ev_corr_fixup;
    wire [8*22-1:0] be_ev_corr_q, be_ev_corr_r, be_ev_corr_y;
    wire [7:0] be_ev_corr_sat;
    wire [127:0] be_ev_corr_o;
    wire [7:0] be_ev_corr_err;

    p3_backend u_backend (
        .clk(clk), .rst_n(sub_rst_n),
        .grp_start(backend_grp_start), .grp_qb(qb_cur),
        .sm_valid(backend_sm_valid), .sm_qb(sm_out_q_id),
        .sm_kb(sm_out_kv_id), .sm_row(sm_out_row_idx),
        .sm_alpha(sm_out_alpha), .sm_dblock(sm_out_d_block),
        .pv_valid(backend_pv_valid), .pv_ready(backend_pv_ready),
        .pv_qb(array_out_q_id), .pv_kb(array_out_kv_id),
        .pv_f(array_out_f), .pv_row(array_row_index), .pv_data(array_row_data),
        .out_valid(backend_out_valid), .out_ready(backend_out_ready),
        .out_qb(backend_out_qb), .out_f(backend_out_f),
        .out_row(backend_out_row), .out_o(backend_out_o),
        .fifo_count_o(backend_fifo_count),
        .norm_done_seen_o(backend_norm_done_seen),
        .grp_idle_o(backend_grp_idle),
        .inv_busy_o(backend_inv_busy),
        .dbg_fifo_peak(be_fifo_peak),
        .dbg_vpu_mul_lanes(be_vpu_mul),
        .dbg_vpu_bypass_lanes(be_vpu_byp),
        .dbg_vpu_zero_lanes(be_vpu_zero),
        .dbg_vpu_beats_mode0(be_vpu_b0),
        .dbg_vpu_beats_mode1(be_vpu_b1),
        .dbg_vpu_beats_mode2(be_vpu_b2),
        .dbg_vpu_beats_mode3(be_vpu_b3),
        .dbg_hist_writes(be_hist_writes),
        .dbg_u1_writes(be_u1_writes),
        .dbg_u_merges(be_u_merges),
        .dbg_corr_enq(be_corr_enq),
        .dbg_err_u_overflow(be_err_u_ov),
        .dbg_err_d_range(be_err_d_range),
        .dbg_err_u_collision(be_err_u_coll),
        .dbg_err_fifo(be_err_fifo),
        .dbg_err_est_stale(be_err_est),
        .dbg_err_hist_stale(be_err_hist),
        .dbg_err_seq(be_err_seq),
        .dbg_inv_tx_count(be_inv_tx),
        .dbg_inv_even_out(be_inv_even),
        .dbg_inv_odd_out(be_inv_odd),
        .dbg_inv_r_valid(be_inv_rvalid),
        .ev_d_valid(be_ev_d_valid), .ev_d_qb(be_ev_d_qb),
        .ev_d_data(be_ev_d_data),
        .ev_inv_valid(be_ev_inv_valid), .ev_inv_qb(be_ev_inv_qb),
        .ev_inv_r(be_ev_inv_r),
        .ev_merge_valid(be_ev_merge_valid), .ev_merge_qb(be_ev_merge_qb),
        .ev_merge_f(be_ev_merge_f), .ev_merge_row(be_ev_merge_row),
        .ev_merge_u(be_ev_merge_u),
        .ev_corr_valid(be_ev_corr_valid), .ev_corr_qb(be_ev_corr_qb),
        .ev_corr_f(be_ev_corr_f), .ev_corr_row(be_ev_corr_row),
        .ev_corr_q0(be_ev_corr_q0), .ev_corr_r0(be_ev_corr_r0),
        .ev_corr_fixup(be_ev_corr_fixup), .ev_corr_q(be_ev_corr_q),
        .ev_corr_r(be_ev_corr_r), .ev_corr_y(be_ev_corr_y),
        .ev_corr_sat(be_ev_corr_sat), .ev_corr_o(be_ev_corr_o),
        .ev_corr_err(be_ev_corr_err)
    );

    // ------------------------------------------------------------------
    // Output bus / write arbitration.
    // ------------------------------------------------------------------
    wire stress_wh_block = stress_en && !stress_wh_released &&
                           (backend_fifo_count < 5'd16);
    wire wr_grant = backend_out_valid && !stress_wh_block;
    assign backend_out_ready = wr_grant;
    assign loader_ext_stall = wr_grant;

    wire [11:0] wr_off_base = {1'b0, (backend_out_qb ? 9'd256 : 9'd0)} +
                              {4'd0, backend_out_row, 5'd0} +
                              {7'd0, backend_out_f, 3'd0};
    wire [87:0] wr_addr_bus;
    genvar wl;
    generate
        for (wl = 0; wl < 8; wl = wl + 1) begin : g_waddr
            wire [11:0] lane_sum = {1'b0, out_base_r} + wr_off_base + wl;
            assign wr_addr_bus[wl*11 +: 11] = lane_sum[10:0];
        end
    endgenerate

    assign sram_wr_mode = wr_grant;
    assign sram_en = wr_grant ? 8'hff : loader_ext_en;
    assign sram_addr = wr_grant ? wr_addr_bus : loader_ext_addr;
    assign sram_wdata = wr_grant ? backend_out_o : 128'd0;

    // ------------------------------------------------------------------
    // Loader request bit bookkeeping.
    // ------------------------------------------------------------------
    reg [9:0] ld_set_mask;
    reg dispatch_any;
    reg [3:0] dispatch_idx;
    reg [1:0] dispatch_kind;
    reg dispatch_blk;
    reg dispatch_qb;
    integer di;
    always @* begin
        dispatch_any = 1'b0;
        dispatch_idx = 4'd0;
        for (di = 0; di < 10; di = di + 1) begin
            if (!dispatch_any && ld_pending[di]) begin
                dispatch_any = 1'b1;
                dispatch_idx = di[3:0];
            end
        end
        dispatch_kind = 2'd0;
        dispatch_blk = 1'b0;
        dispatch_qb = 1'b0;
        case (dispatch_idx)
            4'd0: begin dispatch_kind = 2'd0; dispatch_blk = 1'b0; dispatch_qb = 1'b0; end // Q0
            4'd1: begin dispatch_kind = 2'd1; dispatch_blk = 1'b0; dispatch_qb = 1'b0; end // K0 qb0
            4'd2: begin dispatch_kind = 2'd2; dispatch_blk = 1'b0; dispatch_qb = 1'b0; end // V0 qb0
            4'd3: begin dispatch_kind = 2'd1; dispatch_blk = 1'b1; dispatch_qb = 1'b0; end // K1 qb0
            4'd4: begin dispatch_kind = 2'd2; dispatch_blk = 1'b1; dispatch_qb = 1'b0; end // V1 qb0
            4'd5: begin dispatch_kind = 2'd0; dispatch_blk = 1'b1; dispatch_qb = 1'b1; end // Q1
            4'd6: begin dispatch_kind = 2'd1; dispatch_blk = 1'b0; dispatch_qb = 1'b1; end // K0 qb1
            4'd7: begin dispatch_kind = 2'd2; dispatch_blk = 1'b0; dispatch_qb = 1'b1; end // V0 qb1
            4'd8: begin dispatch_kind = 2'd1; dispatch_blk = 1'b1; dispatch_qb = 1'b1; end // K1 qb1
            default: begin dispatch_kind = 2'd2; dispatch_blk = 1'b1; dispatch_qb = 1'b1; end // V1 qb1
        endcase
    end
    assign loader_load_kind = dispatch_kind;
    assign loader_load_blk = dispatch_blk;
    assign loader_load_valid = dispatch_any && loader_load_ready;
    wire ld_dispatch_fire = loader_load_valid && loader_load_ready;
    wire [9:0] ld_dispatch_oh = ld_dispatch_fire ? (10'b1 << dispatch_idx) : 10'd0;

    wire k1_req_ready;
    wire cross_req_ready = cross_req_armed && (!stress_en || (wr_qb0_cnt != 16'd0));
    always @* begin
        ld_set_mask = 10'd0;
        if (state == ST_GRP_START) begin
            if (qb_cur == 1'b0) begin
                ld_set_mask[0] = 1'b1; // Q0
                ld_set_mask[1] = 1'b1; // K0
            end else if (!ENABLE_CROSS_Q) begin
                ld_set_mask[5] = 1'b1; // Q1
                ld_set_mask[6] = 1'b1; // K0
            end
        end
        if (ENABLE_PREFETCH && (state == ST_QK_CMD)) begin
            if (kb_cur == 1'b0) begin
                if (qb_cur == 1'b0) ld_set_mask[2] = 1'b1; // V0
                else                ld_set_mask[7] = 1'b1; // V0
            end else begin
                if (qb_cur == 1'b0) ld_set_mask[4] = 1'b1; // V1
                else                ld_set_mask[9] = 1'b1; // V1
            end
        end
        if (!ENABLE_PREFETCH && (state == ST_QK_FINISH) && (qf_step == 3'd2)) begin
            if (kb_cur == 1'b0) begin
                if (qb_cur == 1'b0) ld_set_mask[2] = 1'b1;
                else                ld_set_mask[7] = 1'b1;
            end else begin
                if (qb_cur == 1'b0) ld_set_mask[4] = 1'b1;
                else                ld_set_mask[9] = 1'b1;
            end
        end
        if (!stress_en) begin
            if (ENABLE_PREFETCH && (state == ST_PV_CMD) && (kb_cur == 1'b0) && (pv_f == 2'd0)) begin
                if (qb_cur == 1'b0) ld_set_mask[3] = 1'b1;
                else                ld_set_mask[8] = 1'b1;
            end
            if (!ENABLE_PREFETCH && (state == ST_PV_FINISH) && (kb_cur == 1'b0) &&
                (pv_finish_step == 3'd2)) begin
                if (qb_cur == 1'b0) ld_set_mask[3] = 1'b1;
                else                ld_set_mask[8] = 1'b1;
            end
        end else begin
            if (k1_timer_armed && (stress_k1_timer >= 16'd200)) begin
                if (qb_cur == 1'b0) ld_set_mask[3] = 1'b1;
                else                ld_set_mask[8] = 1'b1;
            end
        end
        if (cross_req_ready) begin
            ld_set_mask[5] = 1'b1;
            ld_set_mask[6] = 1'b1;
        end
        ld_set_mask = ld_set_mask & ~ld_ever;
    end
    assign k1_req_ready = stress_k1_timer >= 16'd200;

    // ------------------------------------------------------------------
    // Softmax / P cache / array / backend handshake signals.
    // ------------------------------------------------------------------
    wire stress_sm_trigger = stress_en && (state == ST_SM_WAIT) && (qb_cur == 1'b0) &&
                             (kb_cur == 1'b0) && (sm_commit_row == 3'd0) &&
                             !stress_sm_done && sm_out_valid && (stress_sm_cnt == 2'd0);
    wire stress_sm_hold = (stress_sm_cnt != 2'd0) || stress_sm_trigger;
    wire sm_commit_allow = (state == ST_SM_WAIT) && sm_out_valid && !stress_sm_hold;
    wire sm_commit_fire = sm_commit_allow && pc_wr_ready;
    assign pc_wr_valid = sm_commit_fire;
    assign pc_wr_row = sm_out_row_idx;
    assign pc_wr_data = sm_out_p;
    assign sm_out_ready = sm_commit_fire;
    assign backend_sm_valid = sm_commit_fire;
    assign sm_start = (state == ST_SM_SEND);
    assign sm_go = sm_start && sm_ready;

    assign pc_fill_start_valid = (state == ST_SM_START) && pc_fill_start_ready;
    assign pc_fill_tag = {qb_cur, kb_cur};
    assign pc_use_valid = (state == ST_PV_PREP) && (pv_prep_step == 3'd0) && pc_use_ready;
    assign pc_use_tag = {qb_cur, kb_cur};
    assign pc_rel_valid = (state == ST_PV_FINISH) && (pv_finish_step == 3'd0) && pc_rel_ready;
    assign pc_rel_tag = {qb_cur, kb_cur};

    // Loader use/release gating to only handshake when ready (no spurious errors).
    reg loader_use_want;
    reg [1:0] loader_use_kind_r;
    reg loader_use_blk_r;
    reg loader_rel_want;
    reg [1:0] loader_rel_kind_r;
    reg loader_rel_blk_r;
    always @* begin
        loader_use_want = 1'b0;
        loader_use_kind_r = 2'd0;
        loader_use_blk_r = 1'b0;
        if (state == ST_WAIT_Q) begin
            loader_use_want = 1'b1;
            loader_use_kind_r = 2'd0;
            loader_use_blk_r = qb_cur;
        end else if (state == ST_WAIT_A) begin
            loader_use_want = 1'b1;
            loader_use_kind_r = 2'd1;
            loader_use_blk_r = kb_cur;
        end else if ((state == ST_PV_PREP) && (pv_prep_step == 3'd1)) begin
            loader_use_want = 1'b1;
            loader_use_kind_r = 2'd2;
            loader_use_blk_r = kb_cur;
        end
        loader_rel_want = 1'b0;
        loader_rel_kind_r = 2'd0;
        loader_rel_blk_r = 1'b0;
        if ((state == ST_QK_FINISH) && (qf_step == 3'd0)) begin
            loader_rel_want = 1'b1;
            loader_rel_kind_r = 2'd1;
            loader_rel_blk_r = kb_cur;
        end else if ((state == ST_QK_FINISH) && (qf_step == 3'd1) && (kb_cur == 1'b1)) begin
            loader_rel_want = 1'b1;
            loader_rel_kind_r = 2'd0;
            loader_rel_blk_r = qb_cur;
        end else if ((state == ST_PV_FINISH) && (pv_finish_step == 3'd1)) begin
            loader_rel_want = 1'b1;
            loader_rel_kind_r = 2'd2;
            loader_rel_blk_r = kb_cur;
        end
    end
    assign loader_use_valid = loader_use_want && loader_use_ready;
    assign loader_use_kind = loader_use_kind_r;
    assign loader_use_blk = loader_use_blk_r;
    assign loader_rel_valid = loader_rel_want && loader_rel_ready;
    assign loader_rel_kind = loader_rel_kind_r;
    assign loader_rel_blk = loader_rel_blk_r;

    // Array stream/collect control.
    wire qk_stream = (state == ST_QK_STREAM);
    wire pv_stream = (state == ST_PV_STREAM);
    wire [4:0] b_rd_row_w = {h_cnt[2:0], 2'b00} + {3'd0, pv_f};
    assign q_rd_req = qk_stream;
    assign a_rd_req = qk_stream;
    assign q_rd_row = h_cnt[4:0];
    assign a_rd_row = h_cnt[4:0];
    assign q_rd_tag = qb_cur;
    assign a_rd_tag = kb_cur;
    assign pc_rd_req = pv_stream;
    assign pc_rd_col = h_cnt[2:0];
    assign pc_rd_tag = {qb_cur, kb_cur};
    assign b_rd_req = pv_stream;
    assign b_rd_row = b_rd_row_w;
    assign b_rd_tag = kb_cur;

    assign array_in_valid = qk_stream || pv_stream;
    assign array_in_a_vec = qk_stream ? q_rd_data : pc_rd_data;
    assign array_in_b_vec = qk_stream ? a_rd_data : b_rd_data;

    wire stress_row_trigger = stress_en && (state == ST_QK_COLLECT) &&
                              (qb_cur == 1'b0) && (kb_cur == 1'b0) &&
                              !stress_row_done && array_row_valid &&
                              (array_row_index == 3'd0);
    wire stress_row_hold = (stress_row_cnt != 3'd0) || stress_row_trigger;

    wire pv_phase_collect = (state == ST_PV_COLLECT) && array_row_valid &&
                            (array_out_op == 1'b1);
    assign backend_pv_valid = pv_phase_collect && !stress_row_hold;
    wire pv_row_fire = backend_pv_valid && backend_pv_ready;
    assign array_row_ready = (state == ST_PV_COLLECT) ?
                              (backend_pv_ready && !stress_row_hold) :
                              ((state == ST_QK_COLLECT) ? !stress_row_hold : 1'b0);
    wire qk_row_fire = (state == ST_QK_COLLECT) && array_row_valid &&
                       !stress_row_hold && array_row_ready;

    // ------------------------------------------------------------------
    // Telemetry outputs.
    // ------------------------------------------------------------------
    assign dbg_cycles = cycle_cnt;
    assign dbg_done_cycle = done_cycle_r;
    assign dbg_first_write_cycle = first_write_cycle_r;
    assign dbg_last_write_cycle = last_write_cycle_r;
    assign dbg_read_q = read_q_cnt;
    assign dbg_read_k = read_k_cnt;
    assign dbg_read_v = read_v_cnt;
    assign dbg_writes = write_cnt;
    assign dbg_unique_words = unique_cnt;
    assign dbg_mac = mac_cnt;
    assign dbg_writes_qb0 = wr_qb0_cnt;
    assign dbg_writes_qb1 = wr_qb1_cnt;
    assign dbg_arb_conflict_cycles = conflict_cycles_r;
    assign dbg_arb_max_read_block = max_read_block_r;
    assign dbg_first_conflict_cycle = first_conflict_r;
    assign dbg_bank_wait_cycles = bank_wait_cycles_r;
    assign dbg_write_bp_cycles = write_bp_cycles_r;
    assign dbg_prefetch_overlap_cycles = prefetch_overlap_r;
    assign dbg_wait_cycles = wait_cycles_r;
    assign dbg_stress_row_bp_hits = stress_row_hits_r;
    assign dbg_stress_row_bp_cycles = stress_row_cycles_r;
    assign dbg_stress_pause_hits = stress_pause_hits_r;
    assign dbg_stress_pause_cycles = stress_pause_cycles_r;
    assign dbg_stress_sm_stall_hits = stress_sm_hits_r;
    assign dbg_stress_sm_stall_cycles = stress_sm_cycles_r;
    assign dbg_stress_k1_delay_hit = stress_k1_hit_r;
    assign dbg_stress_k1_delay_cycles = stress_k1_cycles_r;
    assign dbg_stress_write_hold_hit = stress_wh_hit_r;
    assign dbg_stress_write_hold_cycles = stress_wh_cycles_r;
    assign dbg_stress_cross_delay_hit = stress_cross_hit_r;
    assign dbg_stress_cross_delay_cycles = stress_cross_cycles_r;
    assign dbg_err_core = err_core;
    assign dbg_err_load = err_load;
    assign dbg_err_pc = err_pc;
    assign dbg_loader_err_count = {8'd0, loader_err_count};
    assign dbg_pc_err_count = {8'd0, pc_err_count};
    assign dbg_fifo_peak = {11'd0, be_fifo_peak};
    assign dbg_vpu_mul_lanes = be_vpu_mul;
    assign dbg_vpu_bypass_lanes = be_vpu_byp;
    assign dbg_vpu_zero_lanes = be_vpu_zero;
    assign dbg_vpu_beats_mode0 = be_vpu_b0;
    assign dbg_vpu_beats_mode1 = be_vpu_b1;
    assign dbg_vpu_beats_mode2 = be_vpu_b2;
    assign dbg_vpu_beats_mode3 = be_vpu_b3;
    assign dbg_hist_writes = be_hist_writes;
    assign dbg_u1_writes = be_u1_writes;
    assign dbg_u_merges = be_u_merges;
    assign dbg_corr_enq = be_corr_enq;
    assign dbg_err_u_overflow = be_err_u_ov;
    assign dbg_err_d_range = be_err_d_range;
    assign dbg_err_u_collision = be_err_u_coll;
    assign dbg_err_fifo = be_err_fifo;
    assign dbg_err_est_stale = be_err_est;
    assign dbg_err_hist_stale = be_err_hist;
    assign dbg_err_seq = be_err_seq;
    assign dbg_inv_tx_count = be_inv_tx;
    assign dbg_inv_even_out = be_inv_even;
    assign dbg_inv_odd_out = be_inv_odd;
    assign dbg_inv_r_valid = be_inv_rvalid;
    assign ev_d_valid = be_ev_d_valid;
    assign ev_d_qb = be_ev_d_qb;
    assign ev_d_data = be_ev_d_data;
    assign ev_inv_valid = be_ev_inv_valid;
    assign ev_inv_qb = be_ev_inv_qb;
    assign ev_inv_r = be_ev_inv_r;
    assign ev_merge_valid = be_ev_merge_valid;
    assign ev_merge_qb = be_ev_merge_qb;
    assign ev_merge_f = be_ev_merge_f;
    assign ev_merge_row = be_ev_merge_row;
    assign ev_merge_u = be_ev_merge_u;
    assign ev_corr_valid = be_ev_corr_valid;
    assign ev_corr_qb = be_ev_corr_qb;
    assign ev_corr_f = be_ev_corr_f;
    assign ev_corr_row = be_ev_corr_row;
    assign ev_corr_q0 = be_ev_corr_q0;
    assign ev_corr_r0 = be_ev_corr_r0;
    assign ev_corr_fixup = be_ev_corr_fixup;
    assign ev_corr_q = be_ev_corr_q;
    assign ev_corr_r = be_ev_corr_r;
    assign ev_corr_y = be_ev_corr_y;
    assign ev_corr_sat = be_ev_corr_sat;
    assign ev_corr_o = be_ev_corr_o;
    assign ev_corr_err = be_ev_corr_err;

    // ------------------------------------------------------------------
    // Main sequential controller.
    // ------------------------------------------------------------------
    integer si;
    reg [9:0] woff;
    reg [31:0] nxt_cycle;
    reg [15:0] lane_wr_off;
    reg [7:0] seen_this;
    reg [15:0] seen_pop;
    reg [15:0] wr_err_local;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= ST_IDLE;
            start_prev <= 1'b0;
            busy <= 1'b0; done <= 1'b0;
            q_base_r <= 11'd0; k_base_r <= 11'd0; v_base_r <= 11'd0; out_base_r <= 11'd0;
            qb_cur <= 1'b0; kb_cur <= 1'b0; pv_f <= 2'd0;
            h_cnt <= 6'd0; row_cnt <= 4'd0; sm_commit_row <= 3'd0;
            qf_step <= 3'd0; pv_prep_step <= 3'd0; pv_finish_step <= 3'd0;
            row_cnt16 <= 16'd0;
            for (si = 0; si < 8; si = si + 1) score_buf[si] <= 296'd0;
            cycle_cnt <= 32'd0; done_cycle_r <= 32'd0;
            first_write_cycle_r <= 32'd0; last_write_cycle_r <= 32'd0;
            read_q_cnt <= 16'd0; read_k_cnt <= 16'd0; read_v_cnt <= 16'd0;
            write_cnt <= 16'd0; unique_cnt <= 16'd0; mac_cnt <= 16'd0;
            wr_qb0_cnt <= 16'd0; wr_qb1_cnt <= 16'd0;
            seen_words <= 512'd0; err_core <= 16'd0; err_load <= 16'd0; err_pc <= 16'd0;
            ld_err_seen <= 32'd0; pc_err_seen <= 32'd0;
            ld_pending <= 10'd0; ld_ever <= 10'd0;
            ld_err_code_seen <= 8'd0; pc_err_code_seen <= 5'd0;
            cross_req_armed <= 1'b0; cross_wait_timer <= 16'd0;
            first_conflict_r <= 16'd0; conflict_cycles_r <= 16'd0;
            max_read_block_r <= 16'd0; conflict_run_r <= 16'd0;
            bank_wait_cycles_r <= 16'd0; write_bp_cycles_r <= 16'd0;
            prefetch_overlap_r <= 16'd0; wait_cycles_r <= 16'd0;
            stress_pause_cnt <= 3'd0; stress_pause_done <= 1'b0;
            stress_pause_hits_r <= 16'd0; stress_pause_cycles_r <= 16'd0;
            stress_row_cnt <= 3'd0; stress_row_done <= 1'b0;
            stress_row_hits_r <= 16'd0; stress_row_cycles_r <= 16'd0;
            stress_sm_cnt <= 2'd0; stress_sm_done <= 1'b0;
            stress_sm_hits_r <= 16'd0; stress_sm_cycles_r <= 16'd0;
            k1_timer_armed <= 1'b0; stress_k1_timer <= 16'd0;
            stress_k1_hit_r <= 16'd0; stress_k1_cycles_r <= 16'd0;
            stress_wh_released <= 1'b0; stress_wh_hit_r <= 16'd0;
            stress_wh_cycles_r <= 16'd0;
            stress_cross_hit_r <= 16'd0; stress_cross_cycles_r <= 16'd0;
            sm_go_total_r <= 16'd0; sm_alpha_total_r <= 16'd0; sm_p_total_r <= 16'd0;
            sm_grp0_exp_r <= 16'd0; sm_grp0_p_r <= 16'd0;
            sm_grp1_exp_r <= 16'd0; sm_grp1_p_r <= 16'd0;
            array_cmd_valid <= 1'b0; array_cmd_op <= 1'b0;
            array_cmd_q_id <= 1'b0; array_cmd_kv_id <= 1'b0; array_cmd_f <= 2'd0;
            array_pause <= 1'b0;
            loader_err_clear <= 1'b0; pc_err_clear <= 1'b0;
            ev_qk_valid <= 1'b0; ev_qk_qb <= 1'b0; ev_qk_kb <= 1'b0;
            ev_qk_row <= 3'd0; ev_qk_data <= 296'd0;
            ev_sm_valid <= 1'b0; ev_sm_qb <= 1'b0; ev_sm_kb <= 1'b0;
            ev_sm_row <= 3'd0; ev_sm_m0 <= 37'd0; ev_sm_mfinal <= 37'd0;
            ev_sm_alpha <= 16'd0; ev_sm_bypass <= 1'b0;
            ev_sm_dblock <= 19'd0; ev_sm_p <= 128'd0;
            ev_pv_valid <= 1'b0; ev_pv_qb <= 1'b0; ev_pv_kb <= 1'b0;
            ev_pv_f <= 2'd0; ev_pv_row <= 3'd0; ev_pv_data <= 296'd0;
        end else begin
            start_prev <= start;
            loader_err_clear <= 1'b0;
            pc_err_clear <= 1'b0;
            ev_qk_valid <= 1'b0;
            ev_sm_valid <= 1'b0;
            ev_pv_valid <= 1'b0;
            array_cmd_valid <= 1'b0;
            nxt_cycle = cycle_cnt + 32'd1;

            // Cycle counter while active (inclusive of accepted start edge).
            if (state != ST_IDLE)
                cycle_cnt <= nxt_cycle;

            // Global monitors independent of FSM state.
            if (state != ST_IDLE && state != ST_CLEAR) begin
                // Loader read beats actually driven to SRAM.
                if (loader_ext_en == 8'hff) begin
                    case (loader_load_kind_r)
                        2'd0: read_q_cnt <= read_q_cnt + 16'd1;
                        2'd1: read_k_cnt <= read_k_cnt + 16'd1;
                        default: read_v_cnt <= read_v_cnt + 16'd1;
                    endcase
                end
                // MACs on array input handshake.
                if (array_in_valid && array_in_ready)
                    mac_cnt <= mac_cnt + 16'd64;
                // SRAM write beat on write grant.
                if (wr_grant) begin
                    if (write_cnt == 16'd0)
                        first_write_cycle_r <= nxt_cycle[31:0];
                    last_write_cycle_r <= nxt_cycle[31:0];
                    write_cnt <= write_cnt + 16'd1;
                    if (backend_out_qb == 1'b0)
                        wr_qb0_cnt <= wr_qb0_cnt + 16'd1;
                    else
                        wr_qb1_cnt <= wr_qb1_cnt + 16'd1;
                    // Unique/duplicate/range checks over 8 lanes.
                    seen_this = 8'd0;
                    seen_pop = 16'd0;
                    wr_err_local = 16'd0;
                    woff = {1'b0, backend_out_qb, backend_out_row, backend_out_f, 3'b000};
                    for (si = 0; si < 8; si = si + 1) begin
                        lane_wr_off = {8'd0, woff} + si[15:0];
                        if ((lane_wr_off >= 16'd512) ||
                            (({1'b0, out_base_r} + lane_wr_off) >= 16'd2048)) begin
                            wr_err_local = wr_err_local + 16'd1;
                        end else begin
                            if (seen_words[lane_wr_off[8:0]])
                                wr_err_local = wr_err_local + 16'd1;
                            else begin
                                seen_this[si] = 1'b1;
                                seen_pop = seen_pop + 16'd1;
                            end
                            seen_words[lane_wr_off[8:0]] <= 1'b1;
                        end
                    end
                    err_core <= err_core + wr_err_local;
                    unique_cnt <= unique_cnt + seen_pop;
                end
                // Arbitration conflict: write granted while loader wants a read beat.
                if (wr_grant && loader_loading) begin
                    conflict_cycles_r <= conflict_cycles_r + 16'd1;
                    if (first_conflict_r == 16'd0)
                        first_conflict_r <= nxt_cycle[15:0];
                    if (conflict_run_r + 16'd1 > max_read_block_r)
                        max_read_block_r <= conflict_run_r + 16'd1;
                    conflict_run_r <= conflict_run_r + 16'd1;
                end else begin
                    conflict_run_r <= 16'd0;
                end
                if (backend_out_valid && !wr_grant)
                    write_bp_cycles_r <= write_bp_cycles_r + 16'd1;
                if (loader_loading && (array_busy || backend_grp_idle == 1'b0 && backend_norm_done_seen))
                    prefetch_overlap_r <= prefetch_overlap_r + 16'd1;
                if (((state == ST_WAIT_Q) || (state == ST_WAIT_A) ||
                     ((state == ST_PV_PREP) && (pv_prep_step != 3'd2))) )
                    bank_wait_cycles_r <= bank_wait_cycles_r + 16'd1;
                if ((state == ST_GROUP_WAIT) || (state == ST_FINAL_WAIT))
                    wait_cycles_r <= wait_cycles_r + 16'd1;
                // Stress counters.
                if (stress_pause_cnt != 3'd0) begin
                    stress_pause_cnt <= stress_pause_cnt - 3'd1;
                    stress_pause_cycles_r <= stress_pause_cycles_r + 16'd1;
                end
                if (stress_row_cnt != 3'd0) begin
                    stress_row_cnt <= stress_row_cnt - 3'd1;
                    stress_row_cycles_r <= stress_row_cycles_r + 16'd1;
                end
                if (stress_sm_cnt != 2'd0) begin
                    stress_sm_cnt <= stress_sm_cnt - 2'd1;
                    stress_sm_cycles_r <= stress_sm_cycles_r + 16'd1;
                end
                if (stress_en && k1_timer_armed && !ld_ever[qb_cur ? 8 : 3]) begin
                    if (stress_k1_timer < 16'd1000)
                        stress_k1_timer <= stress_k1_timer + 16'd1;
                end
                if (cross_req_armed && !ld_ever[5]) begin
                    if (cross_wait_timer < 16'd10000)
                        cross_wait_timer <= cross_wait_timer + 16'd1;
                end
                if (stress_en && !stress_wh_released) begin
                    if (backend_out_valid && (backend_fifo_count < 5'd16))
                        stress_wh_cycles_r <= stress_wh_cycles_r + 16'd1;
                    if (backend_fifo_count == 5'd16) begin
                        stress_wh_released <= 1'b1;
                        stress_wh_hit_r <= 16'd1;
                    end
                end
                // Loader protocol error record.
                if (loader_err_valid && !ld_err_seen[loader_err_code]) begin
                    ld_err_seen[loader_err_code] <= 1'b1;
                    ld_err_code_seen <= {3'd0, loader_err_code};
                    err_load <= err_load + 16'd1;
                end
                if (pc_err_valid && !pc_err_seen[pc_err_code]) begin
                    pc_err_seen[pc_err_code] <= 1'b1;
                    pc_err_code_seen <= pc_err_code;
                    err_pc <= err_pc + 16'd1;
                end
            end

            // Loader pending request updates.
            ld_pending <= (ld_pending | ld_set_mask) & ~ld_dispatch_oh;
            ld_ever <= ld_ever | ld_set_mask;
            if (ld_set_mask[5] && cross_req_armed) begin
                if (stress_en) begin
                    stress_cross_hit_r <= stress_cross_hit_r + 16'd1;
                    stress_cross_cycles_r <= cross_wait_timer;
                end
                cross_req_armed <= 1'b0;
            end
            if (stress_en) begin
                if (ld_set_mask[3] || ld_set_mask[8]) begin
                    if (k1_timer_armed && stress_k1_timer >= 16'd200) begin
                        stress_k1_hit_r <= stress_k1_hit_r + 16'd1;
                        stress_k1_cycles_r <= stress_k1_timer;
                    end
                end
            end

            // Event pulses from array/handshake.
            if (sm_go) begin
                sm_go_total_r <= sm_go_total_r + 16'd1;
                if (kb_cur)
                    sm_alpha_total_r <= sm_alpha_total_r + 16'd1;
            end
            if (sm_commit_fire)
                sm_p_total_r <= sm_p_total_r + 16'd1;
            // Snapshot the per-group counters just before the qb=1 group switch
            // asserts the SM soft reset.
            if ((state == ST_GROUP_WAIT) && (qb_cur == 1'b0) &&
                backend_norm_done_seen && backend_grp_idle && (wr_qb0_cnt == 16'd32)) begin
                sm_grp0_exp_r <= sm_dbg_exp;
                sm_grp0_p_r <= sm_dbg_p;
            end
            if (state == ST_FINAL_WAIT) begin
                sm_grp1_exp_r <= sm_dbg_exp;
                sm_grp1_p_r <= sm_dbg_p;
            end
            if (qk_row_fire) begin
                ev_qk_valid <= 1'b1;
                ev_qk_qb <= qb_cur;
                ev_qk_kb <= kb_cur;
                ev_qk_row <= array_row_index;
                ev_qk_data <= array_row_data;
            end
            if (sm_commit_fire) begin
                ev_sm_valid <= 1'b1;
                ev_sm_qb <= sm_out_q_id;
                ev_sm_kb <= sm_out_kv_id;
                ev_sm_row <= sm_out_row_idx;
                ev_sm_m0 <= sm_out_m0;
                ev_sm_mfinal <= sm_out_m_final;
                ev_sm_alpha <= sm_out_alpha;
                ev_sm_bypass <= sm_out_bypass;
                ev_sm_dblock <= sm_out_d_block;
                ev_sm_p <= sm_out_p;
            end
            if (pv_row_fire) begin
                ev_pv_valid <= 1'b1;
                ev_pv_qb <= array_out_q_id;
                ev_pv_kb <= array_out_kv_id;
                ev_pv_f <= array_out_f;
                ev_pv_row <= array_row_index;
                ev_pv_data <= array_row_data;
            end

            // FSM.
            case (state)
                ST_IDLE: begin
                    done <= 1'b0;
                    busy <= 1'b0;
                    if (start && !start_prev) begin
                        q_base_r <= q_base_addr;
                        k_base_r <= k_base_addr;
                        v_base_r <= v_base_addr;
                        out_base_r <= out_base_addr;
                        busy <= 1'b1;
                        done <= 1'b0;
                        cycle_cnt <= 32'd1;
                        state <= ST_CLEAR;
                    end
                end

                ST_CLEAR: begin
                    // Submodules are held in reset by sub_rst_n during this state.
                    qb_cur <= 1'b0; kb_cur <= 1'b0; pv_f <= 2'd0;
                    h_cnt <= 6'd0; row_cnt <= 4'd0; sm_commit_row <= 3'd0;
                    qf_step <= 3'd0; pv_prep_step <= 3'd0; pv_finish_step <= 3'd0;
                    done <= 1'b0;
                    read_q_cnt <= 16'd0; read_k_cnt <= 16'd0; read_v_cnt <= 16'd0;
                    write_cnt <= 16'd0; unique_cnt <= 16'd0; mac_cnt <= 16'd0;
                    wr_qb0_cnt <= 16'd0; wr_qb1_cnt <= 16'd0;
                    seen_words <= 512'd0;
                    err_core <= 16'd0; err_load <= 16'd0; err_pc <= 16'd0;
                    ld_pending <= 10'd0; ld_ever <= 10'd0;
                    ld_err_seen <= 32'd0; pc_err_seen <= 32'd0;
                    first_write_cycle_r <= 32'd0; last_write_cycle_r <= 32'd0;
                    done_cycle_r <= 32'd0;
                    cross_req_armed <= 1'b0; cross_wait_timer <= 16'd0;
                    first_conflict_r <= 16'd0; conflict_cycles_r <= 16'd0;
                    max_read_block_r <= 16'd0; conflict_run_r <= 16'd0;
                    bank_wait_cycles_r <= 16'd0; write_bp_cycles_r <= 16'd0;
                    prefetch_overlap_r <= 16'd0; wait_cycles_r <= 16'd0;
                    stress_pause_cnt <= 3'd0; stress_pause_done <= 1'b0;
                    stress_pause_hits_r <= 16'd0; stress_pause_cycles_r <= 16'd0;
                    stress_row_cnt <= 3'd0; stress_row_done <= 1'b0;
                    stress_row_hits_r <= 16'd0; stress_row_cycles_r <= 16'd0;
                    stress_sm_cnt <= 2'd0; stress_sm_done <= 1'b0;
                    stress_sm_hits_r <= 16'd0; stress_sm_cycles_r <= 16'd0;
                    k1_timer_armed <= 1'b0; stress_k1_timer <= 16'd0;
                    stress_k1_hit_r <= 16'd0; stress_k1_cycles_r <= 16'd0;
                    stress_wh_released <= 1'b0; stress_wh_hit_r <= 16'd0;
                    stress_wh_cycles_r <= 16'd0;
                    stress_cross_hit_r <= 16'd0; stress_cross_cycles_r <= 16'd0;
                    sm_go_total_r <= 16'd0; sm_alpha_total_r <= 16'd0; sm_p_total_r <= 16'd0;
                    sm_grp0_exp_r <= 16'd0; sm_grp0_p_r <= 16'd0;
                    sm_grp1_exp_r <= 16'd0; sm_grp1_p_r <= 16'd0;
                    state <= ST_LSTART;
                end

                ST_LSTART: begin
                    state <= ST_GRP_START;
                end

                ST_GRP_START: begin
                    h_cnt <= 6'd0; row_cnt <= 4'd0; sm_commit_row <= 3'd0;
                    pv_f <= 2'd0; kb_cur <= 1'b0;
                    cross_req_armed <= 1'b0;  // re-armed at QK1 finish
                    cross_wait_timer <= 16'd0;
                    k1_timer_armed <= 1'b0; stress_k1_timer <= 16'd0;
                    state <= ST_WAIT_Q;
                end

                ST_WAIT_Q: begin
                    if (loader_use_valid && loader_use_ready) begin
                        if (loader_q_tag != qb_cur)
                            err_core <= err_core + 16'd1;
                        state <= ST_WAIT_A;
                    end
                end

                ST_WAIT_A: begin
                    if (loader_use_valid && loader_use_ready) begin
                        if (loader_a_tag != kb_cur)
                            err_core <= err_core + 16'd1;
                        h_cnt <= 6'd0; row_cnt <= 4'd0;
                        state <= ST_QK_CMD;
                    end
                end

                ST_QK_CMD: begin
                    if (array_cmd_ready) begin
                        array_cmd_valid <= 1'b1;
                        array_cmd_op <= 1'b0;
                        array_cmd_q_id <= qb_cur;
                        array_cmd_kv_id <= kb_cur;
                        array_cmd_f <= 2'd0;
                        h_cnt <= 6'd0;
                        state <= ST_QK_STREAM;
                    end
                end

                ST_QK_STREAM: begin
                    // Optional stress pause once during first QK stream at h_cnt==3.
                    if (stress_en && (qb_cur == 1'b0) && (kb_cur == 1'b0) &&
                        !stress_pause_done && (h_cnt == 6'd3) &&
                        (stress_pause_cnt == 3'd0)) begin
                        stress_pause_cnt <= 3'd2;
                        stress_pause_done <= 1'b1;
                        stress_pause_hits_r <= stress_pause_hits_r + 16'd1;
                    end
                    array_pause <= (stress_pause_cnt != 3'd0) ||
                                   (stress_en && (qb_cur == 1'b0) && (kb_cur == 1'b0) &&
                                    !stress_pause_done && (h_cnt == 6'd3));
                    if (array_in_valid && array_in_ready) begin
                        if (h_cnt == 6'd31) begin
                            row_cnt <= 4'd0;
                            state <= ST_QK_COLLECT;
                        end else begin
                            h_cnt <= h_cnt + 6'd1;
                        end
                    end
                    if (qk_stream && (!q_rd_ok || !a_rd_ok))
                        err_core <= err_core + 16'd1;
                end

                ST_QK_COLLECT: begin
                    array_pause <= 1'b0;
                    if (stress_row_trigger) begin
                        stress_row_cnt <= 3'd2;
                        stress_row_done <= 1'b1;
                        stress_row_hits_r <= stress_row_hits_r + 16'd1;
                        stress_row_cycles_r <= stress_row_cycles_r + 16'd1;
                    end
                    if (qk_row_fire) begin
                        score_buf[array_row_index] <= array_row_data;
                        if (array_row_index == 3'd7) begin
                            qf_step <= 3'd0;
                            state <= ST_QK_FINISH;
                        end
                    end
                end

                ST_QK_FINISH: begin
                    if (qf_step == 3'd0) begin
                        if (loader_rel_valid && loader_rel_ready) begin
                            if (loader_a_tag != kb_cur)
                                err_core <= err_core + 16'd1;
                            qf_step <= 3'd1;
                        end
                    end else if (qf_step == 3'd1) begin
                        if (kb_cur == 1'b0) begin
                            qf_step <= 3'd2;
                        end else if (loader_rel_valid && loader_rel_ready) begin
                            if (loader_q_tag != qb_cur)
                                err_core <= err_core + 16'd1;
                            qf_step <= 3'd2;
                        end
                    end else begin
                        if ((qb_cur == 1'b0) && (kb_cur == 1'b1) && ENABLE_CROSS_Q) begin
                            cross_req_armed <= 1'b1;
                            cross_wait_timer <= 16'd0;
                        end
                        state <= ST_SM_START;
                    end
                end

                ST_SM_START: begin
                    sm_commit_row <= 3'd0;
                    if (pc_fill_start_valid && pc_fill_start_ready) begin
                        state <= ST_SM_SEND;
                    end
                end

                ST_SM_SEND: begin
                    // One block-level go per SM block; wait for the eight
                    // captured maxima and an idle Exp pipeline.
                    if (sm_go)
                        state <= ST_SM_WAIT;
                end

                ST_SM_WAIT: begin
                    if (stress_sm_trigger) begin
                        stress_sm_cnt <= 2'd2;
                        stress_sm_done <= 1'b1;
                        stress_sm_hits_r <= stress_sm_hits_r + 16'd1;
                        stress_sm_cycles_r <= stress_sm_cycles_r + 16'd1;
                    end
                    if (sm_commit_fire) begin
                        if (sm_out_row_idx != sm_commit_row)
                            err_core <= err_core + 16'd1;
                        if ((sm_out_q_id != qb_cur) || (sm_out_kv_id != kb_cur))
                            err_core <= err_core + 16'd1;
                        if (sm_commit_row == 3'd7) begin
                            state <= ST_SM_FINISH;
                        end else begin
                            sm_commit_row <= sm_commit_row + 3'd1;
                        end
                    end
                end

                ST_SM_FINISH: begin
                    pv_f <= 2'd0;
                    pv_prep_step <= 3'd0;
                    state <= ST_PV_PREP;
                end

                ST_PV_PREP: begin
                    if (pv_prep_step == 3'd0) begin
                        if (pc_use_valid && pc_use_ready) begin
                            if (pc_tag != {qb_cur, kb_cur})
                                err_core <= err_core + 16'd1;
                            pv_prep_step <= 3'd1;
                        end
                    end else if (pv_prep_step == 3'd1) begin
                        if (loader_use_valid && loader_use_ready) begin
                            if (loader_b_tag != kb_cur)
                                err_core <= err_core + 16'd1;
                            pv_prep_step <= 3'd2;
                        end
                    end else begin
                        h_cnt <= 6'd0;
                        state <= ST_PV_CMD;
                    end
                end

                ST_PV_CMD: begin
                    if ((qb_cur == 1'b0) && (kb_cur == 1'b0) && (pv_f == 2'd0) &&
                        !k1_timer_armed && stress_en) begin
                        k1_timer_armed <= 1'b1;
                        stress_k1_timer <= 16'd0;
                    end
                    if (array_cmd_ready) begin
                        array_cmd_valid <= 1'b1;
                        array_cmd_op <= 1'b1;
                        array_cmd_q_id <= qb_cur;
                        array_cmd_kv_id <= kb_cur;
                        array_cmd_f <= pv_f;
                        h_cnt <= 6'd0;
                        state <= ST_PV_STREAM;
                    end
                end

                ST_PV_STREAM: begin
                    if (array_in_valid && array_in_ready) begin
                        if (h_cnt == 6'd7) begin
                            row_cnt <= 4'd0;
                            state <= ST_PV_COLLECT;
                        end else begin
                            h_cnt <= h_cnt + 6'd1;
                        end
                    end
                    if (pv_stream && (!pc_rd_ok || !b_rd_ok))
                        err_core <= err_core + 16'd1;
                end

                ST_PV_COLLECT: begin
                    if (pv_row_fire) begin
                        if (array_row_index == 3'd7) begin
                            if (pv_f == 2'd3) begin
                                pv_finish_step <= 3'd0;
                                state <= ST_PV_FINISH;
                            end else begin
                                pv_f <= pv_f + 2'd1;
                                h_cnt <= 6'd0;
                                state <= ST_PV_CMD;
                            end
                        end
                    end
                end

                ST_PV_FINISH: begin
                    if (pv_finish_step == 3'd0) begin
                        if (pc_rel_valid && pc_rel_ready) begin
                            if (pc_tag != {qb_cur, kb_cur})
                                err_core <= err_core + 16'd1;
                            pv_finish_step <= 3'd1;
                        end
                    end else if (pv_finish_step == 3'd1) begin
                        if (loader_rel_valid && loader_rel_ready) begin
                            if (loader_b_tag != kb_cur)
                                err_core <= err_core + 16'd1;
                            pv_finish_step <= 3'd2;
                        end
                    end else begin
                        if (kb_cur == 1'b0) begin
                            kb_cur <= 1'b1;
                            h_cnt <= 6'd0;
                            state <= ST_WAIT_A;
                        end else begin
                            state <= ST_GROUP_WAIT;
                        end
                    end
                end

                ST_GROUP_WAIT: begin
                    if ((qb_cur == 1'b0) && backend_norm_done_seen &&
                        backend_grp_idle && (wr_qb0_cnt == 16'd32)) begin
                        qb_cur <= 1'b1;
                        kb_cur <= 1'b0;
                        state <= ST_GRP_START;
                    end else if ((qb_cur == 1'b1) && backend_norm_done_seen &&
                                 backend_grp_idle && (wr_qb1_cnt == 16'd32)) begin
                        state <= ST_FINAL_WAIT;
                    end
                end

                ST_FINAL_WAIT: begin
                    if ((write_cnt == 16'd64) && (unique_cnt == 16'd512) &&
                        backend_grp_idle && backend_norm_done_seen &&
                        !loader_loading &&
                        (loader_q_state == 2'd0) && (loader_a_state == 2'd0) &&
                        (loader_b_state == 2'd0) && (ld_pending == 10'd0) &&
                        !array_busy && (pc_state == 2'd0)) begin
                        done <= 1'b1;
                        busy <= 1'b0;
                        done_cycle_r <= nxt_cycle;
                        state <= ST_IDLE;
                    end
                end

                default: state <= ST_IDLE;
            endcase
        end
    end

    wire [2:0] sm_rd_opt;
    opt_sm #(.E(EXP_MODE)) u_softmax (
        .clk(clk), .rst_n(sm_rst_n),
        .capture(qk_row_fire), .cr(array_row_index), .scores(array_row_data),
        .start(sm_start), .kv(kb_cur), .qb(qb_cur), .ready(sm_ready),
        .rd(sm_rd_opt), .sd(score_buf[sm_rd_opt]),
        .valid(sm_out_valid), .accept(sm_out_ready),
        .row(sm_out_row_idx), .qtag(sm_out_q_id), .ktag(sm_out_kv_id),
        .old(sm_out_m0), .fin(sm_out_m_final),
        .alpha(sm_out_alpha), .bypass(sm_out_bypass),
        .denom(sm_out_d_block), .weights(sm_out_p),
        .dbg_go_count(sm_dbg_go), .dbg_exp_batches(sm_dbg_exp),
        .dbg_alpha_batches(sm_dbg_alpha), .dbg_p_batches(sm_dbg_p),
        .dbg_valid_batches(sm_dbg_valid)
    );

`ifndef SYNTHESIS
    // Core-side protocol assertions for the block softmax interface.
    always @(posedge clk) begin
        if (rst_n && (state != ST_CLEAR)) begin
            if (sm_out_valid && ((sm_out_q_id != qb_cur) || (sm_out_kv_id != kb_cur)))
                $error("core: SM output tag mismatch qb=%0d kb=%0d", qb_cur, kb_cur);
            if (sm_commit_fire && (sm_out_row_idx != sm_commit_row))
                $error("core: SM row order mismatch expected=%0d got=%0d",
                       sm_commit_row, sm_out_row_idx);
            if ((state == ST_SM_WAIT) && sm_go)
                $error("core: second SM go while waiting");
            if ((state != ST_SM_SEND) && (state != ST_SM_WAIT) &&
                (state != ST_SM_FINISH) && sm_out_valid)
                $error("core: SM output outside SM states");
            if ((state == ST_SM_FINISH) && (sm_commit_row != 3'd7))
                $error("core: SM finished without eight committed rows");
        end
    end
`endif
endmodule
