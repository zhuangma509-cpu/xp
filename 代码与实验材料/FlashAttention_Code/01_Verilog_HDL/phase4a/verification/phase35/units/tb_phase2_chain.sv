`timescale 1ns/1ps
// Phase-2 chain testbench (simulation only).
// Official simple_sram_8port -> real loader/caches -> shared 8x8 array -> real Softmax
// frontend -> real P cache -> same array for PV -> raw tagged exports.
//
// Compile-time configuration: -DEXP_MODE=0/1 -DENABLE_PREFETCH=0/1
// Working-directory files:
//   q.mem, k.mem, v.mem : 512 16-bit words each (private per-case stimulus)
//   chain_cfg.txt       : 8 integers:
//       row_bp pause_mode sm_bp ext_stall_mode stall_duration max_cycles r1 r2
// Outputs:
//   rtl_scores.csv, rtl_rows.csv, rtl_pv.csv, chain_trace.csv, chain_summary.txt
module tb_phase2_chain;
`ifndef EXP_MODE
`define EXP_MODE 0
`endif
`ifndef ENABLE_PREFETCH
`define ENABLE_PREFETCH 1
`endif
    localparam EXP_MODE_P = `EXP_MODE;
    localparam PREFETCH_EN = `ENABLE_PREFETCH;
    localparam Q_BASE = 11'd0;
    localparam K_BASE = 11'd512;
    localparam V_BASE = 11'd1024;
    localparam DEPTH = 2048;

    localparam PH_IDLE = 0, PH_INIT = 1, PH_QK_STREAM = 2, PH_QK_COLLECT = 3,
               PH_BANK_OP = 4, PH_WAIT_BANK = 5, PH_SOFTMAX = 6,
               PH_PV_STREAM = 7, PH_PV_COLLECT = 8, PH_CLEANUP = 9;

    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg rst_n;

    // Loader/cache interface
    reg loader_start;
    reg [10:0] q_base_addr, k_base_addr, v_base_addr;
    wire [7:0] ext_en;
    wire [87:0] ext_addr;
    wire [127:0] ext_rdata;
    reg ext_stall;
    reg load_valid;
    wire load_ready;
    reg [1:0] load_kind;
    reg load_blk;
    wire load_done_valid;
    wire [1:0] load_done_kind;
    wire load_done_blk;
    reg use_valid;
    wire use_ready;
    reg [1:0] use_kind;
    reg use_blk;
    reg rel_valid;
    wire rel_ready;
    reg [1:0] rel_kind;
    reg rel_blk;
    reg q_rd_req;
    reg [4:0] q_rd_row;
    reg q_rd_tag;
    wire [127:0] q_rd_data;
    wire q_rd_ok;
    reg a_rd_req;
    reg [4:0] a_rd_row;
    reg a_rd_tag;
    wire [127:0] a_rd_data;
    wire a_rd_ok;
    reg b_rd_req;
    reg [4:0] b_rd_row;
    reg b_rd_tag;
    wire [127:0] b_rd_data;
    wire b_rd_ok;
    wire [1:0] q_state, a_state, b_state;
    wire q_tag, a_tag, b_tag;
    wire loading;
    wire [1:0] load_kind_r;
    wire load_blk_r;
    wire [4:0] beat_r;
    wire [15:0] dbg_total_beats;
    wire [7:0] dbg_done_count;
    wire [15:0] dbg_stall_cycles;
    wire [15:0] dbg_use_count;
    wire [15:0] dbg_rel_count;
    wire cfg_prefetch_en;
    wire loader_err_valid;
    wire [4:0] loader_err_code;
    wire [1:0] loader_err_kind;
    wire loader_err_tag;
    wire [4:0] loader_err_row;
    wire [7:0] loader_err_count;
    reg loader_err_clear;

    // P cache interface
    reg pc_fill_start_valid;
    wire pc_fill_start_ready;
    reg [1:0] pc_fill_tag;
    reg pc_wr_valid;
    wire pc_wr_ready;
    reg [2:0] pc_wr_row;
    reg [127:0] pc_wr_data;
    reg pc_use_valid;
    wire pc_use_ready;
    reg [1:0] pc_use_tag;
    reg pc_rel_valid;
    wire pc_rel_ready;
    reg [1:0] pc_rel_tag;
    reg pc_rd_req;
    reg [2:0] pc_rd_col;
    reg [1:0] pc_rd_tag;
    wire [127:0] pc_rd_data;
    wire pc_rd_ok;
    wire [1:0] pc_state;
    wire [1:0] pc_tag;
    wire [7:0] pc_row_valid;
    wire [7:0] dbg_pc_wr_count;
    wire [7:0] dbg_pc_fill_count;
    wire [15:0] dbg_pc_use_count;
    wire [15:0] dbg_pc_rel_count;
    wire [15:0] dbg_pc_rd_count;
    wire pc_err_valid;
    wire [4:0] pc_err_code;
    wire [1:0] pc_err_tag;
    wire [2:0] pc_err_row;
    wire [7:0] pc_err_count;
    reg pc_err_clear;

    // Shared array interface
    reg array_pause;
    reg array_cmd_valid;
    wire array_cmd_ready;
    reg array_cmd_op;
    reg array_cmd_q_id;
    reg array_cmd_kv_id;
    reg [1:0] array_cmd_f;
    reg array_in_valid;
    wire array_in_ready;
    reg [127:0] array_in_a_vec;
    reg [127:0] array_in_b_vec;
    wire array_row_valid;
    reg array_row_ready;
    wire [2:0] array_row_index;
    wire [295:0] array_row_data;
    wire array_out_op;
    wire array_out_q_id;
    wire array_out_kv_id;
    wire [1:0] array_out_f;
    wire array_busy;
    wire [15:0] array_dbg_run_cycles;
    wire [5:0] array_dbg_inputs_accepted;
    wire [383:0] array_dbg_mac_counts;

    // Softmax frontend interface
    reg sm_in_valid;
    wire sm_in_ready;
    reg [2:0] sm_in_row_idx;
    reg sm_in_q_id;
    reg sm_in_kv_id;
    reg [295:0] sm_in_s;
    wire sm_out_valid;
    reg sm_out_ready;
    wire [2:0] sm_out_row_idx;
    wire sm_out_q_id;
    wire sm_out_kv_id;
    wire [295:0] sm_out_s;
    wire [36:0] sm_out_m0;
    wire [36:0] sm_out_m_final;
    wire [15:0] sm_out_alpha;
    wire sm_out_bypass;
    wire [18:0] sm_out_d_block;
    wire [127:0] sm_out_p;

    phase2_loader #(
        .ADDR_W(11), .DEPTH(2048), .ENABLE_PREFETCH(`ENABLE_PREFETCH)
    ) u_loader (
        .clk(clk), .rst_n(rst_n), .start(loader_start),
        .q_base_addr(q_base_addr), .k_base_addr(k_base_addr), .v_base_addr(v_base_addr),
        .ext_en(ext_en), .ext_addr(ext_addr), .ext_rdata(ext_rdata), .ext_stall(ext_stall),
        .load_valid(load_valid), .load_ready(load_ready),
        .load_kind(load_kind), .load_blk(load_blk),
        .load_done_valid(load_done_valid), .load_done_kind(load_done_kind),
        .load_done_blk(load_done_blk),
        .use_valid(use_valid), .use_ready(use_ready), .use_kind(use_kind), .use_blk(use_blk),
        .rel_valid(rel_valid), .rel_ready(rel_ready), .rel_kind(rel_kind), .rel_blk(rel_blk),
        .q_rd_req(q_rd_req), .q_rd_row(q_rd_row), .q_rd_tag(q_rd_tag),
        .q_rd_data(q_rd_data), .q_rd_ok(q_rd_ok),
        .a_rd_req(a_rd_req), .a_rd_row(a_rd_row), .a_rd_tag(a_rd_tag),
        .a_rd_data(a_rd_data), .a_rd_ok(a_rd_ok),
        .b_rd_req(b_rd_req), .b_rd_row(b_rd_row), .b_rd_tag(b_rd_tag),
        .b_rd_data(b_rd_data), .b_rd_ok(b_rd_ok),
        .q_state(q_state), .q_tag(q_tag),
        .a_state(a_state), .a_tag(a_tag),
        .b_state(b_state), .b_tag(b_tag),
        .loading(loading), .load_kind_r(load_kind_r), .load_blk_r(load_blk_r),
        .beat_r(beat_r), .dbg_total_beats(dbg_total_beats),
        .dbg_done_count(dbg_done_count), .dbg_stall_cycles(dbg_stall_cycles),
        .dbg_use_count(dbg_use_count), .dbg_rel_count(dbg_rel_count),
        .cfg_prefetch_en(cfg_prefetch_en),
        .err_valid(loader_err_valid), .err_code(loader_err_code),
        .err_kind(loader_err_kind), .err_tag(loader_err_tag),
        .err_row(loader_err_row), .err_count(loader_err_count),
        .err_clear(loader_err_clear)
    );

    p_cache u_pc (
        .clk(clk), .rst_n(rst_n),
        .fill_start_valid(pc_fill_start_valid), .fill_start_ready(pc_fill_start_ready),
        .fill_tag(pc_fill_tag),
        .wr_valid(pc_wr_valid), .wr_ready(pc_wr_ready), .wr_row(pc_wr_row), .wr_data(pc_wr_data),
        .use_valid(pc_use_valid), .use_ready(pc_use_ready), .use_tag(pc_use_tag),
        .rel_valid(pc_rel_valid), .rel_ready(pc_rel_ready), .rel_tag(pc_rel_tag),
        .rd_req(pc_rd_req), .rd_col(pc_rd_col), .rd_tag(pc_rd_tag),
        .rd_data(pc_rd_data), .rd_ok(pc_rd_ok),
        .p_state(pc_state), .p_tag(pc_tag), .p_row_valid(pc_row_valid),
        .dbg_wr_count(dbg_pc_wr_count), .dbg_fill_count(dbg_pc_fill_count),
        .dbg_use_count(dbg_pc_use_count), .dbg_rel_count(dbg_pc_rel_count),
        .dbg_rd_count(dbg_pc_rd_count),
        .err_valid(pc_err_valid), .err_code(pc_err_code), .err_tag(pc_err_tag),
        .err_row(pc_err_row), .err_count(pc_err_count), .err_clear(pc_err_clear)
    );

    systolic_array u_array (
        .clk(clk), .rst_n(rst_n), .pause(array_pause),
        .cmd_valid(array_cmd_valid), .cmd_ready(array_cmd_ready), .cmd_op(array_cmd_op),
        .cmd_q_id(array_cmd_q_id), .cmd_kv_id(array_cmd_kv_id), .cmd_f(array_cmd_f),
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

    softmax_frontend #(.EXP_MODE(EXP_MODE_P)) u_softmax (
        .clk(clk), .rst_n(rst_n),
        .in_valid(sm_in_valid), .in_ready(sm_in_ready),
        .in_row_idx(sm_in_row_idx), .in_q_id(sm_in_q_id), .in_kv_id(sm_in_kv_id),
        .in_s(sm_in_s),
        .out_valid(sm_out_valid), .out_ready(sm_out_ready),
        .out_row_idx(sm_out_row_idx), .out_q_id(sm_out_q_id), .out_kv_id(sm_out_kv_id),
        .out_s(sm_out_s), .out_m0(sm_out_m0), .out_m_final(sm_out_m_final),
        .out_alpha(sm_out_alpha), .out_bypass(sm_out_bypass),
        .out_d_block(sm_out_d_block), .out_p(sm_out_p)
    );

    // Official external SRAM fixture; write mode is used only by TB preload.
    reg tb_owns_sram;
    reg [7:0] tb_en;
    reg [87:0] tb_addr;
    reg [127:0] tb_wdata;
    wire sram_wr_mode = tb_owns_sram ? 1'b1 : 1'b0;
    wire [7:0] sram_en = tb_owns_sram ? tb_en : ext_en;
    wire [87:0] sram_addr = tb_owns_sram ? tb_addr : ext_addr;
    wire [127:0] sram_wdata = tb_owns_sram ? tb_wdata : 128'd0;
    wire [127:0] sram_rdata;
    simple_sram_8port #(.DATA_W(16), .ADDR_W(11), .DEPTH(DEPTH)) u_sram (
        .clk(clk), .wr_mode(sram_wr_mode), .en(sram_en), .addr(sram_addr),
        .wdata(sram_wdata), .rdata(sram_rdata)
    );
    assign ext_rdata = sram_rdata;

    reg [15:0] stimulus [0:1535];
    reg [36:0] score_buf [0:127];

    // Config
    integer cfg_row_bp, cfg_pause, cfg_sm_bp, cfg_ext_stall_mode;
    integer cfg_stall_duration, cfg_max_cycles, cfg_r1, cfg_r2;
    integer cfg_fd, cfg_rc;

    // Files
    integer scores_fd, rows_fd, pv_fd, tr_fd, sum_fd;

    // Bookkeeping
    integer cyc = 0;
    integer start_cycle = 0, end_cycle = 0, first_output_cycle = 0;
    reg meas_started = 1'b0, meas_active = 1'b0, meas_done = 1'b0;

    integer m_read_beats = 0, m_read_q = 0, m_read_k = 0, m_read_v = 0;
    integer m_overlap_busy = 0, m_overlap_compute = 0;
    integer m_wait_cycles = 0, m_ext_stall_cycles = 0;
    integer m_cmd_fire = 0, m_input_accept = 0, m_input_gap = 0;
    integer m_row_handshakes = 0, m_row_valid_cycles = 0;
    integer m_array_pause_cycles = 0, m_row_bp_cycles = 0, m_sm_bp_cycles = 0;

    integer qk_tx_count = 0, pv_tx_count = 0;
    integer qk_mac_total = 0, pv_mac_total = 0, gen_mac_total = 0;
    integer tx_index = 0;
    integer scores_exported = 0, softmax_rows_exported = 0, pv_exported = 0;
    integer tb_wait_active = 0;
    integer tb_phase = PH_IDLE;

    function integer get_state;
        input integer kind;
        begin
            if (kind == 0) get_state = q_state;
            else if (kind == 1) get_state = a_state;
            else get_state = b_state;
        end
    endfunction

    function integer get_tag;
        input integer kind;
        begin
            if (kind == 0) get_tag = q_tag;
            else if (kind == 1) get_tag = a_tag;
            else get_tag = b_tag;
        end
    endfunction

    function integer exp_addr_chain;
        input integer kind;
        input integer blk;
        input integer beat;
        input integer lane;
        begin
            if (kind == 0)
                exp_addr_chain = 0 + 256*blk + 32*lane + beat;
            else if (kind == 1)
                exp_addr_chain = 512 + 256*blk + 32*lane + beat;
            else
                exp_addr_chain = 1024 + 256*blk + 8*beat + lane;
        end
    endfunction

    // ext_stall controller: mode 1 stalls the first cfg_stall_duration cycles of each K1 load.
    integer stall_left = 0;
    reg prev_loading = 1'b0;
    always @(negedge clk) begin
        if (cfg_ext_stall_mode == 1) begin
            if (loading && (load_kind_r == 2'd1) && (load_blk_r == 1'b1) && !prev_loading)
                stall_left = cfg_stall_duration;
            if (loading && (load_kind_r == 2'd1) && (load_blk_r == 1'b1) && (stall_left > 0)) begin
                ext_stall = 1'b1;
                stall_left = stall_left - 1;
            end else begin
                ext_stall = 1'b0;
            end
        end else begin
            ext_stall = 1'b0;
        end
        prev_loading = loading;
    end

    // Posedge monitor / cycle trace / protocol checks.
    integer mlane, eaddr, ebase, eoff;
    reg [10:0] gaddr;
    reg [15:0] gword;
    always @(posedge clk) begin
        cyc = cyc + 1;
        if (cyc > cfg_max_cycles) begin
            $display("CHAIN_FAIL cycle=%0d module=tb_phase2_chain event=TIMEOUT max_cycles=%0d phase=%0d",
                     cyc, cfg_max_cycles, tb_phase);
            $finish;
        end
        if (rst_n && !tb_owns_sram) begin
            if (loader_start && !meas_started) begin
                meas_started = 1'b1;
                meas_active = 1'b1;
                start_cycle = cyc;
            end
            if (meas_active) begin
                if (loader_err_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=PROTO code=%0d kind=%0d tag=%0d row=%0d count=%0d",
                             cyc, loader_err_code, loader_err_kind, loader_err_tag, loader_err_row, loader_err_count);
                    $finish;
                end
                if (pc_err_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=p_cache event=PROTO code=%0d tag=%0d row=%0d count=%0d",
                             cyc, pc_err_code, pc_err_tag, pc_err_row, pc_err_count);
                    $finish;
                end
                if (ext_stall && (ext_en !== 8'h00)) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=STALL_EN_NOT_ZERO raw_ext_en=%02x expected=00",
                             cyc, ext_en);
                    $finish;
                end
                if (ext_en !== 8'h00) begin
                    if (ext_en !== 8'hff) begin
                        $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=PARTIAL_EN raw=%02x expected=ff", cyc, ext_en);
                        $finish;
                    end
                    if (!loading || ext_stall) begin
                        $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=EN_WHEN_INACTIVE loading=%0d stall=%0d",
                                 cyc, loading, ext_stall);
                        $finish;
                    end
                    if ((^ext_addr) === 1'bx) begin
                        $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=X_ADDR kind=%0d tag=%0d beat=%0d raw=%h expected=known",
                                 cyc, load_kind_r, load_blk_r, beat_r, ext_addr);
                        $finish;
                    end
                    for (mlane = 0; mlane < 8; mlane = mlane + 1) begin
                        eaddr = exp_addr_chain(load_kind_r, load_blk_r, beat_r, mlane);
                        gaddr = ext_addr[mlane*11 +: 11];
                        gword = sram_rdata[mlane*16 +: 16];
                        if (eaddr < 0 || eaddr >= 1536) begin
                            $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=ADDR_RANGE lane=%0d raw=%0d expected=<1536",
                                     cyc, mlane, eaddr);
                            $finish;
                        end
                        if (gaddr !== eaddr) begin
                            $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=ADDR_MISMATCH kind=%0d tag=%0d beat=%0d row=%0d lane=%0d raw=%0d expected=%0d",
                                     cyc, load_kind_r, load_blk_r, beat_r, beat_r, mlane, gaddr, eaddr);
                            $finish;
                        end
                        if (gword !== stimulus[eaddr]) begin
                            $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=RAW_MISMATCH kind=%0d tag=%0d beat=%0d row=%0d lane=%0d raw=%04x expected=%04x",
                                     cyc, load_kind_r, load_blk_r, beat_r, beat_r, mlane, gword, stimulus[eaddr]);
                            $finish;
                        end
                    end
                    m_read_beats = m_read_beats + 1;
                    if (load_kind_r == 2'd0) m_read_q = m_read_q + 1;
                    else if (load_kind_r == 2'd1) m_read_k = m_read_k + 1;
                    else m_read_v = m_read_v + 1;
                    if (array_busy) m_overlap_busy = m_overlap_busy + 1;
                    if (array_busy && !array_row_valid) m_overlap_compute = m_overlap_compute + 1;
                end else if (loading && !ext_stall) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=EN_LOW_WHILE_LOADING kind=%0d tag=%0d beat=%0d raw=00 expected=ff",
                             cyc, load_kind_r, load_blk_r, beat_r);
                    $finish;
                end
                if (loading && ext_stall)
                    m_ext_stall_cycles = m_ext_stall_cycles + 1;

                if (array_cmd_valid && array_cmd_ready)
                    m_cmd_fire = m_cmd_fire + 1;
                if (array_in_valid && array_in_ready) begin
                    m_input_accept = m_input_accept + 1;
                    if (((^array_in_a_vec) === 1'bx) || ((^array_in_b_vec) === 1'bx)) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=X_INPUT tag=%0d/%0d raw=%h/%h expected=known",
                                 cyc, array_cmd_q_id, array_cmd_kv_id, array_in_a_vec, array_in_b_vec);
                        $finish;
                    end
                end
                if (array_busy && !array_row_valid && array_in_ready && !array_in_valid)
                    m_input_gap = m_input_gap + 1;
                if (array_row_valid) begin
                    if ((^array_row_data) === 1'bx) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=X_ROW op=%0d qb=%0d kv=%0d f=%0d row=%0d raw=%h expected=known",
                                 cyc, array_out_op, array_out_q_id, array_out_kv_id, array_out_f, array_row_index, array_row_data);
                        $finish;
                    end
                    m_row_valid_cycles = m_row_valid_cycles + 1;
                    if (!array_row_ready)
                        m_row_bp_cycles = m_row_bp_cycles + 1;
                    if (array_row_ready) begin
                        m_row_handshakes = m_row_handshakes + 1;
                        if (first_output_cycle == 0)
                            first_output_cycle = cyc;
                    end
                end
                if (sm_out_valid && ((^sm_out_p) === 1'bx || (^sm_out_s) === 1'bx)) begin
                    $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=X_OUT raw_p=%h raw_s=%h expected=known",
                             cyc, sm_out_p, sm_out_s);
                    $finish;
                end
                if (sm_out_valid && !sm_out_ready)
                    m_sm_bp_cycles = m_sm_bp_cycles + 1;
                if (array_pause && array_busy)
                    m_array_pause_cycles = m_array_pause_cycles + 1;
                if (tb_wait_active)
                    m_wait_cycles = m_wait_cycles + 1;
                if (q_rd_req && !q_rd_ok) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=ILLEGAL_Q_READ tag=%0d row=%0d raw=%h expected=ok",
                             cyc, q_rd_tag, q_rd_row, q_rd_data);
                    $finish;
                end
                if (a_rd_req && !a_rd_ok) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=ILLEGAL_A_READ tag=%0d row=%0d raw=%h expected=ok",
                             cyc, a_rd_tag, a_rd_row, a_rd_data);
                    $finish;
                end
                if (b_rd_req && !b_rd_ok) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=ILLEGAL_B_READ tag=%0d row=%0d raw=%h expected=ok",
                             cyc, b_rd_tag, b_rd_row, b_rd_data);
                    $finish;
                end
                if (pc_rd_req && !pc_rd_ok) begin
                    $display("CHAIN_FAIL cycle=%0d module=p_cache event=ILLEGAL_P_READ tag=%0d col=%0d raw=%032x expected=ok",
                             cyc, pc_rd_tag, pc_rd_col, pc_rd_data);
                    $finish;
                end

                $fdisplay(tr_fd, "%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                    cyc, tb_phase, array_busy, array_row_valid, array_out_op, array_out_q_id, array_out_kv_id, array_out_f,
                    array_in_ready, array_in_valid, array_row_ready, array_row_index,
                    sm_in_ready, sm_in_valid, sm_out_valid, sm_out_ready,
                    loading, load_kind_r, load_blk_r, beat_r, dbg_total_beats,
                    (ext_en !== 8'h00), ext_stall,
                    q_state, a_state, b_state, q_tag, a_tag, b_tag,
                    pc_state, pc_tag, pc_row_valid, pc_wr_valid,
                    tb_wait_active, array_pause,
                    ((ext_en !== 8'h00) && array_busy),
                    ((ext_en !== 8'h00) && array_busy && !array_row_valid));

                if (array_row_valid && array_row_ready && (array_out_op === 1'b1) &&
                    (array_out_q_id === 1'b1) && (array_out_kv_id === 1'b1) &&
                    (array_out_f === 2'd3) && (array_row_index === 3'd7)) begin
                    end_cycle = cyc;
                    meas_active = 1'b0;
                    meas_done = 1'b1;
                end
            end
        end
    end

    task issue_load_only;
        input integer k, b;
        begin
            load_kind = k;
            load_blk = b;
            #1;
            if (!load_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=CMD_LOAD_NOT_READY kind=%0d tag=%0d loading=%0d states=%0d/%0d/%0d",
                         cyc, k, b, loading, q_state, a_state, b_state);
                $finish;
            end
            load_valid = 1'b1;
            @(negedge clk);
            load_valid = 1'b0;
        end
    endtask

    task issue_array_only;
        input integer op, qb, kb, f;
        begin
            array_cmd_op = op;
            array_cmd_q_id = qb;
            array_cmd_kv_id = kb;
            array_cmd_f = f;
            array_cmd_valid = 1'b1;
            #1;
            if (!array_cmd_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=systolic_array event=CMD_NOT_READY op=%0d qb=%0d kb=%0d f=%0d",
                         cyc, op, qb, kb, f);
                $finish;
            end
            @(negedge clk);
            array_cmd_valid = 1'b0;
        end
    endtask

    task issue_array_and_load;
        input integer op, qb, kb, f, lkind, lblk;
        begin
            array_cmd_op = op;
            array_cmd_q_id = qb;
            array_cmd_kv_id = kb;
            array_cmd_f = f;
            array_cmd_valid = 1'b1;
            load_kind = lkind;
            load_blk = lblk;
            load_valid = 1'b1;
            #1;
            if (!array_cmd_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=systolic_array event=CMD_NOT_READY op=%0d qb=%0d kb=%0d f=%0d",
                         cyc, op, qb, kb, f);
                $finish;
            end
            if (!load_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=CMD_LOAD_NOT_READY kind=%0d tag=%0d loading=%0d states=%0d/%0d/%0d",
                         cyc, lkind, lblk, loading, q_state, a_state, b_state);
                $finish;
            end
            @(negedge clk);
            array_cmd_valid = 1'b0;
            load_valid = 1'b0;
        end
    endtask

    task acquire_bank;
        input integer k, b;
        begin
            tb_phase = PH_BANK_OP;
            use_kind = k;
            use_blk = b;
            #1;
            if (!use_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=USE_NOT_READY kind=%0d tag=%0d states=%0d/%0d/%0d",
                         cyc, k, b, q_state, a_state, b_state);
                $finish;
            end
            use_valid = 1'b1;
            @(negedge clk);
            use_valid = 1'b0;
            #1;
            if (get_state(k) != 3) begin
                $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=USE_NOT_READING kind=%0d tag=%0d state=%0d",
                         cyc, k, b, get_state(k));
                $finish;
            end
        end
    endtask

    task release_bank;
        input integer k, b;
        begin
            tb_phase = PH_BANK_OP;
            rel_kind = k;
            rel_blk = b;
            #1;
            if (!rel_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=REL_NOT_READY kind=%0d tag=%0d states=%0d/%0d/%0d",
                         cyc, k, b, q_state, a_state, b_state);
                $finish;
            end
            rel_valid = 1'b1;
            @(negedge clk);
            rel_valid = 1'b0;
            #1;
            if (get_state(k) != 0) begin
                $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=REL_NOT_EMPTY kind=%0d tag=%0d state=%0d",
                         cyc, k, b, get_state(k));
                $finish;
            end
        end
    endtask

    task wait_loader_ready;
        input integer k, b;
        integer wguard;
        begin
            tb_phase = PH_WAIT_BANK;
            tb_wait_active = 1;
            wguard = 0;
            while (!((get_state(k) == 2) && (get_tag(k) == b))) begin
                @(negedge clk);
                wguard = wguard + 1;
                if (wguard > 5000) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=WAIT_TIMEOUT kind=%0d tag=%0d state=%0d got_tag=%0d",
                             cyc, k, b, get_state(k), get_tag(k));
                    $finish;
                end
            end
            tb_wait_active = 0;
        end
    endtask

    task stream_qk;
        input integer qb, kb;
        integer h, guard, pit;
        reg [127:0] av, bv;
        begin
            tb_phase = PH_QK_STREAM;
            h = 0;
            while (h < 32) begin
                q_rd_req = 1'b1; q_rd_row = h; q_rd_tag = qb;
                a_rd_req = 1'b1; a_rd_row = h; a_rd_tag = kb;
                #1;
                if (!q_rd_ok || !a_rd_ok) begin
                    $display("CHAIN_FAIL cycle=%0d module=phase2_loader event=QK_READ_NOT_OK qb=%0d kb=%0d row=%0d q_ok=%0d a_ok=%0d",
                             cyc, qb, kb, h, q_rd_ok, a_rd_ok);
                    $finish;
                end
                av = q_rd_data;
                bv = a_rd_data;
                array_in_a_vec = av;
                array_in_b_vec = bv;
                array_in_valid = 1'b1;
                if (cfg_pause != 0 && (h == 0 || h == 3)) begin
                    q_rd_req = 1'b0;
                    a_rd_req = 1'b0;
                    array_pause = 1'b1;
                    #1;
                    if (array_in_ready) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_DID_NOT_BLOCK qb=%0d kb=%0d h=%0d",
                                 cyc, qb, kb, h);
                        $finish;
                    end
                    if (array_dbg_inputs_accepted != h) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_ACCEPT_CHANGED raw=%0d expected=%0d h=%0d",
                                 cyc, array_dbg_inputs_accepted, h, h);
                        $finish;
                    end
                    repeat (2) begin
                        @(negedge clk);
                        #1;
                        if (array_in_ready) begin
                            $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_DID_NOT_HOLD qb=%0d kb=%0d h=%0d",
                                     cyc, qb, kb, h);
                            $finish;
                        end
                        if (array_dbg_inputs_accepted != h) begin
                            $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_ACCEPT_CHANGED raw=%0d expected=%0d h=%0d",
                                     cyc, array_dbg_inputs_accepted, h, h);
                            $finish;
                        end
                    end
                    array_pause = 1'b0;
                    q_rd_req = 1'b1;
                    a_rd_req = 1'b1;
                    #1;
                end
                guard = 0;
                #1;
                while (!array_in_ready) begin
                    @(negedge clk);
                    #1;
                    guard = guard + 1;
                    if (guard > 1000) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=INPUT_HANDSHAKE_TIMEOUT qb=%0d kb=%0d h=%0d",
                                 cyc, qb, kb, h);
                        $finish;
                    end
                end
                @(negedge clk);
                h = h + 1;
            end
            array_in_valid = 1'b0;
            q_rd_req = 1'b0;
            a_rd_req = 1'b0;
            if (cfg_pause != 0) begin
                array_pause = 1'b1;
                #1;
                if (array_row_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=DRAIN_ROW_DURING_PAUSE qb=%0d kb=%0d", cyc, qb, kb);
                    $finish;
                end
                @(negedge clk);
                #1;
                if (array_row_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=DRAIN_ROW_DURING_PAUSE qb=%0d kb=%0d", cyc, qb, kb);
                    $finish;
                end
                @(negedge clk);
                #1;
                if (array_row_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=DRAIN_ROW_DURING_PAUSE qb=%0d kb=%0d", cyc, qb, kb);
                    $finish;
                end
                array_pause = 1'b0;
                #1;
            end
            tb_phase = PH_QK_COLLECT;
        end
    endtask

    task stream_pv;
        input integer qb, kb, f;
        integer h, guard;
        reg [127:0] av, bv;
        reg [1:0] tag;
        begin
            tb_phase = PH_PV_STREAM;
            tag = (qb * 2) + kb;
            h = 0;
            while (h < 8) begin
                pc_rd_req = 1'b1; pc_rd_col = h; pc_rd_tag = tag;
                b_rd_req = 1'b1; b_rd_row = (4*h + f); b_rd_tag = kb;
                #1;
                if (!pc_rd_ok || !b_rd_ok) begin
                    $display("CHAIN_FAIL cycle=%0d event=PV_READ_NOT_OK qb=%0d kb=%0d f=%0d h=%0d p_ok=%0d b_ok=%0d",
                             cyc, qb, kb, f, h, pc_rd_ok, b_rd_ok);
                    $finish;
                end
                av = pc_rd_data;
                bv = b_rd_data;
                array_in_a_vec = av;
                array_in_b_vec = bv;
                array_in_valid = 1'b1;
                if (cfg_pause != 0 && (h == 0 || h == 3)) begin
                    pc_rd_req = 1'b0;
                    b_rd_req = 1'b0;
                    array_pause = 1'b1;
                    #1;
                    if (array_in_ready) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_DID_NOT_BLOCK_PV qb=%0d kb=%0d f=%0d h=%0d",
                                 cyc, qb, kb, f, h);
                        $finish;
                    end
                    if (array_dbg_inputs_accepted != h) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_ACCEPT_CHANGED_PV raw=%0d expected=%0d",
                                 cyc, array_dbg_inputs_accepted, h);
                        $finish;
                    end
                    repeat (2) begin
                        @(negedge clk);
                        #1;
                        if (array_in_ready) begin
                            $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_DID_NOT_HOLD_PV qb=%0d kb=%0d f=%0d h=%0d",
                                     cyc, qb, kb, f, h);
                            $finish;
                        end
                        if (array_dbg_inputs_accepted != h) begin
                            $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PAUSE_ACCEPT_CHANGED_PV raw=%0d expected=%0d",
                                     cyc, array_dbg_inputs_accepted, h);
                            $finish;
                        end
                    end
                    array_pause = 1'b0;
                    pc_rd_req = 1'b1;
                    b_rd_req = 1'b1;
                    #1;
                end
                guard = 0;
                #1;
                while (!array_in_ready) begin
                    @(negedge clk);
                    #1;
                    guard = guard + 1;
                    if (guard > 1000) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=INPUT_HANDSHAKE_TIMEOUT_PV qb=%0d kb=%0d f=%0d h=%0d",
                                 cyc, qb, kb, f, h);
                        $finish;
                    end
                end
                @(negedge clk);
                h = h + 1;
            end
            array_in_valid = 1'b0;
            pc_rd_req = 1'b0;
            b_rd_req = 1'b0;
            if (cfg_pause != 0) begin
                array_pause = 1'b1;
                #1;
                if (array_row_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=DRAIN_ROW_DURING_PAUSE_PV qb=%0d kb=%0d f=%0d", cyc, qb, kb, f);
                    $finish;
                end
                @(negedge clk);
                #1;
                if (array_row_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=DRAIN_ROW_DURING_PAUSE_PV qb=%0d kb=%0d f=%0d", cyc, qb, kb, f);
                    $finish;
                end
                @(negedge clk);
                #1;
                if (array_row_valid) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=DRAIN_ROW_DURING_PAUSE_PV qb=%0d kb=%0d f=%0d", cyc, qb, kb, f);
                    $finish;
                end
                array_pause = 1'b0;
                #1;
            end
            tb_phase = PH_PV_COLLECT;
        end
    endtask

    task collect_rows;
        input integer op, qb, kb, f;
        integer row, col, guard, Kexp, pe;
        reg bp_done;
        reg [295:0] held_data;
        reg [2:0] held_idx;
        reg held_op, held_q, held_kv;
        reg [1:0] held_f;
        reg [36:0] w37;
        begin
            tb_phase = (op == 0) ? PH_QK_COLLECT : PH_PV_COLLECT;
            row = 0; guard = 0; bp_done = 0;
            array_row_ready = 1'b0;
            while (row < 8) begin
                @(negedge clk);
                guard = guard + 1;
                if (guard > 5000) begin
                    $display("CHAIN_FAIL cycle=%0d module=systolic_array event=ROW_TIMEOUT op=%0d qb=%0d kb=%0d f=%0d row=%0d",
                             cyc, op, qb, kb, f, row);
                    $finish;
                end
                if (array_row_valid) begin
                    if (array_row_index !== row) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=ROW_ORDER op=%0d qb=%0d kb=%0d f=%0d raw_row=%0d expected_row=%0d",
                                 cyc, op, qb, kb, f, array_row_index, row);
                        $finish;
                    end
                    if (array_out_op !== op || array_out_q_id !== qb ||
                        array_out_kv_id !== kb || array_out_f !== f) begin
                        $display("CHAIN_FAIL cycle=%0d module=systolic_array event=ROW_TAG op=%0d qb=%0d kb=%0d f=%0d got=%0d/%0d/%0d/%0d row=%0d",
                                 cyc, op, qb, kb, f, array_out_op, array_out_q_id, array_out_kv_id, array_out_f, row);
                        $finish;
                    end
                    if (cfg_row_bp != 0 && ((tx_index % 4) == 0) && (row == 0 || row == 7) && !bp_done) begin
                        array_row_ready = 1'b0;
                        held_data = array_row_data;
                        held_idx = array_row_index;
                        held_op = array_out_op; held_q = array_out_q_id;
                        held_kv = array_out_kv_id; held_f = array_out_f;
                        repeat (2) begin
                            @(negedge clk);
                            if (!array_row_valid || array_row_index !== held_idx ||
                                array_row_data !== held_data || array_out_op !== held_op ||
                                array_out_q_id !== held_q || array_out_kv_id !== held_kv ||
                                array_out_f !== held_f) begin
                                $display("CHAIN_FAIL cycle=%0d module=systolic_array event=ROW_STABILITY op=%0d qb=%0d kb=%0d f=%0d row=%0d",
                                         cyc, op, qb, kb, f, row);
                                $finish;
                            end
                        end
                        bp_done = 1;
                    end
                    if (op == 0) begin
                        for (col = 0; col < 8; col = col + 1) begin
                            w37 = array_row_data[col*37 +: 37];
                            score_buf[kb*64 + row*8 + col] = w37;
                            $fdisplay(scores_fd, "%0d,%0d,%0d,%0d,%010x", qb, kb, row, col, w37);
                            scores_exported = scores_exported + 1;
                        end
                    end else begin
                        for (col = 0; col < 8; col = col + 1) begin
                            w37 = array_row_data[col*37 +: 37];
                            if (w37[36:35] != 2'b00) begin
                                $display("CHAIN_FAIL cycle=%0d module=systolic_array event=PV_OVERFLOW_37 qb=%0d kb=%0d f=%0d row=%0d col=%0d raw=%010x expected_hi00=%010x",
                                         cyc, qb, kb, f, row, col, w37, {2'b00, w37[34:0]});
                                $finish;
                            end
                            $fdisplay(pv_fd, "%0d,%0d,%0d,%0d,%0d,%010x", qb, kb, f, row, col, w37);
                            pv_exported = pv_exported + 1;
                        end
                    end
                    array_row_ready = 1'b1;
                    row = row + 1;
                end
            end
            @(negedge clk);
            array_row_ready = 1'b0;
            if (array_row_valid) begin
                $display("CHAIN_FAIL cycle=%0d module=systolic_array event=ROW_STILL_VALID op=%0d qb=%0d kb=%0d f=%0d",
                         cyc, op, qb, kb, f);
                $finish;
            end
            Kexp = (op == 0) ? 32 : 8;
            if (array_dbg_inputs_accepted !== Kexp) begin
                $display("CHAIN_FAIL cycle=%0d module=systolic_array event=INPUT_COUNT op=%0d qb=%0d kb=%0d f=%0d raw=%0d expected=%0d",
                         cyc, op, qb, kb, f, array_dbg_inputs_accepted, Kexp);
                $finish;
            end
            for (pe = 0; pe < 64; pe = pe + 1) begin
                if (array_dbg_mac_counts[pe*6 +: 6] !== Kexp) begin
                    $display("CHAIN_FAIL cycle=%0d module=pe event=MAC_COUNT pe=%0d op=%0d qb=%0d kb=%0d f=%0d row_tag=%0d raw=%0d expected=%0d",
                             cyc, pe, op, qb, kb, f, pe, array_dbg_mac_counts[pe*6 +: 6], Kexp);
                    $finish;
                end
            end
            if (op == 0) begin
                qk_tx_count = qk_tx_count + 1;
                qk_mac_total = qk_mac_total + Kexp * 64;
            end else begin
                pv_tx_count = pv_tx_count + 1;
                pv_mac_total = pv_mac_total + Kexp * 64;
            end
            gen_mac_total = gen_mac_total + Kexp * 64;
            tx_index = tx_index + 1;
        end
    endtask

    task run_qk_block;
        input integer qb, kb, load_en, lkind, lblk;
        begin
            if (load_en != 0)
                issue_array_and_load(0, qb, kb, 0, lkind, lblk);
            else
                issue_array_only(0, qb, kb, 0);
            stream_qk(qb, kb);
            collect_rows(0, qb, kb, 0);
        end
    endtask

    task run_pv_block;
        input integer qb, kb, load_first, lkind, lblk;
        integer f;
        reg [1:0] tag;
        begin
            tag = (qb * 2) + kb;
            tb_phase = PH_PV_STREAM;
            pc_use_tag = tag;
            #1;
            if (!pc_use_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=USE_NOT_READY tag=%0d qb=%0d kb=%0d state=%0d ptag=%0d",
                         cyc, tag, qb, kb, pc_state, pc_tag);
                $finish;
            end
            pc_use_valid = 1'b1;
            @(negedge clk);
            pc_use_valid = 1'b0;
            #1;
            if (pc_state != 3) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=USE_NOT_READING state=%0d", cyc, pc_state);
                $finish;
            end
            for (f = 0; f < 4; f = f + 1) begin
                if (f == 0 && load_first != 0)
                    issue_array_and_load(1, qb, kb, f, lkind, lblk);
                else
                    issue_array_only(1, qb, kb, f);
                stream_pv(qb, kb, f);
                collect_rows(1, qb, kb, f);
            end
            pc_rel_tag = tag;
            #1;
            if (!pc_rel_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=REL_NOT_READY tag=%0d state=%0d", cyc, tag, pc_state);
                $finish;
            end
            pc_rel_valid = 1'b1;
            @(negedge clk);
            pc_rel_valid = 1'b0;
            release_bank(2, kb);
            #1;
            if (pc_state !== 0) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=REL_STATE state=%0d", cyc, pc_state);
                $finish;
            end
        end
    endtask

    task run_softmax_block;
        input integer qb, kb;
        integer row, col, guard, i;
        reg [1:0] tag;
        reg [295:0] svec, sv;
        reg [36:0] m0v, mfv;
        reg [15:0] alphav;
        reg bypassv;
        reg [18:0] dv;
        reg [127:0] pv;
        reg [15:0] pword;
        begin
            tb_phase = PH_SOFTMAX;
            tag = (qb * 2) + kb;
            pc_fill_tag = tag;
            #1;
            if (!pc_fill_start_ready) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=FILL_START_NOT_READY state=%0d", cyc, pc_state);
                $finish;
            end
            pc_fill_start_valid = 1'b1;
            @(negedge clk);
            pc_fill_start_valid = 1'b0;
            if (pc_state !== 1 || pc_tag !== tag || pc_row_valid !== 8'h00) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=FILL_STATE state=%0d tag=%0d rv=%02x",
                         cyc, pc_state, pc_tag, pc_row_valid);
                $finish;
            end
            for (row = 0; row < 8; row = row + 1) begin
                guard = 0;
                while (!sm_in_ready) begin
                    @(negedge clk);
                    guard = guard + 1;
                    if (guard > 500) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=IN_READY_TIMEOUT qb=%0d kb=%0d row=%0d",
                                 cyc, qb, kb, row);
                        $finish;
                    end
                end
                svec = 296'd0;
                for (col = 0; col < 8; col = col + 1)
                    svec[col*37 +: 37] = score_buf[kb*64 + row*8 + col];
                sm_in_row_idx = row;
                sm_in_q_id = qb;
                sm_in_kv_id = kb;
                sm_in_s = svec;
                sm_in_valid = 1'b1;
                @(negedge clk);
                sm_in_valid = 1'b0;

                guard = 0;
                sm_out_ready = 1'b0;
                while (!sm_out_valid) begin
                    @(negedge clk);
                    guard = guard + 1;
                    if (guard > 500) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=OUT_VALID_TIMEOUT qb=%0d kb=%0d row=%0d",
                                 cyc, qb, kb, row);
                        $finish;
                    end
                end
                if (sm_out_row_idx !== row || sm_out_q_id !== qb || sm_out_kv_id !== kb) begin
                    $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=OUT_TAG qb=%0d kb=%0d row=%0d got=%0d/%0d/%0d",
                             cyc, qb, kb, row, sm_out_row_idx, sm_out_q_id, sm_out_kv_id);
                    $finish;
                end
                if (sm_out_s !== svec) begin
                    $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=S_ECHO qb=%0d kb=%0d row=%0d",
                             cyc, qb, kb, row);
                    $finish;
                end
                // optional softmax output backpressure hold
                if (cfg_sm_bp != 0 && (row == 0 || row == 7)) begin
                    m0v = sm_out_m0; mfv = sm_out_m_final; alphav = sm_out_alpha;
                    bypassv = sm_out_bypass; dv = sm_out_d_block; pv = sm_out_p;
                    sv = sm_out_s;
                    repeat (2) begin
                        @(negedge clk);
                        if (!sm_out_valid || sm_out_row_idx !== row ||
                            sm_out_q_id !== qb || sm_out_kv_id !== kb ||
                            sm_out_s !== sv || sm_out_m0 !== m0v || sm_out_m_final !== mfv ||
                            sm_out_alpha !== alphav || sm_out_bypass !== bypassv ||
                            sm_out_d_block !== dv || sm_out_p !== pv) begin
                            $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=OUT_STABILITY qb=%0d kb=%0d row=%0d",
                                     cyc, qb, kb, row);
                            $finish;
                        end
                    end
                end
                m0v = sm_out_m0;
                mfv = sm_out_m_final;
                alphav = sm_out_alpha;
                bypassv = sm_out_bypass;
                dv = sm_out_d_block;
                pv = sm_out_p;
                sv = sm_out_s;

                if (dv > 19'd262144) begin
                    $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=D_RANGE qb=%0d kb=%0d row=%0d raw=%0d max=262144",
                             cyc, qb, kb, row, dv);
                    $finish;
                end
                for (col = 0; col < 8; col = col + 1) begin
                    pword = pv[col*16 +: 16];
                    if (pword > 16'd32768) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=P_RANGE qb=%0d kb=%0d row=%0d col=%0d raw=%0d max=32768",
                                 cyc, qb, kb, row, col, pword);
                        $finish;
                    end
                end
                if (kb == 0) begin
                    if (dv == 0) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=D1_ZERO qb=%0d row=%0d", cyc, qb, row);
                        $finish;
                    end
                    if (bypassv !== 1'b0 || alphav !== 16'd0 || m0v !== mfv) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=BLOCK0_FIELDS qb=%0d row=%0d bypass=%0d alpha=%0d m0=%010x mf=%010x",
                                 cyc, qb, row, bypassv, alphav, m0v, mfv);
                        $finish;
                    end
                end else begin
                    if (alphav > 16'd32768) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=ALPHA_RANGE qb=%0d row=%0d raw=%0d max=32768",
                                 cyc, qb, row, alphav);
                        $finish;
                    end
                    if (bypassv && alphav !== 16'd32768) begin
                        $display("CHAIN_FAIL cycle=%0d module=softmax_frontend event=BYPASS_ALPHA qb=%0d row=%0d bypass=1 alpha=%0d expected=32768",
                                 cyc, qb, row, alphav);
                        $finish;
                    end
                end

                $fwrite(rows_fd, "%0d,%0d,%0d,%010x,%010x,%04x,%0d,%05x",
                        qb, kb, row, m0v, mfv, alphav, bypassv, dv);
                for (col = 0; col < 8; col = col + 1)
                    $fwrite(rows_fd, ",%010x", sv[col*37 +: 37]);
                for (col = 0; col < 8; col = col + 1)
                    $fwrite(rows_fd, ",%04x", pv[col*16 +: 16]);
                $fwrite(rows_fd, "\n");
                softmax_rows_exported = softmax_rows_exported + 1;

                pc_wr_row = row;
                pc_wr_data = pv;
                #1;
                if (!pc_wr_ready) begin
                    $display("CHAIN_FAIL cycle=%0d module=p_cache event=WR_NOT_READY qb=%0d kb=%0d row=%0d state=%0d rv=%02x",
                             cyc, qb, kb, row, pc_state, pc_row_valid);
                    $finish;
                end
                pc_wr_valid = 1'b1;
                sm_out_ready = 1'b1;
                @(negedge clk);
                pc_wr_valid = 1'b0;
                sm_out_ready = 1'b0;
                if (!pc_row_valid[row]) begin
                    $display("CHAIN_FAIL cycle=%0d module=p_cache event=ROW_NOT_WRITTEN qb=%0d kb=%0d row=%0d rv=%02x",
                             cyc, qb, kb, row, pc_row_valid);
                    $finish;
                end
            end
            if (pc_state !== 2 || pc_tag !== tag || pc_row_valid !== 8'hff) begin
                $display("CHAIN_FAIL cycle=%0d module=p_cache event=FILL_DONE state=%0d tag=%0d rv=%02x",
                         cyc, pc_state, pc_tag, pc_row_valid);
                $finish;
            end
        end
    endtask

    task run_group;
        input integer qb;
        begin
            tb_phase = PH_INIT;
            issue_load_only(0, qb);
            wait_loader_ready(0, qb);
            issue_load_only(1, 0);
            wait_loader_ready(1, 0);
            acquire_bank(0, qb);
            acquire_bank(1, 0);

            // QK0 + (ON) prefetch B/V0
            if (PREFETCH_EN != 0)
                run_qk_block(qb, 0, 1, 2, 0);
            else
                run_qk_block(qb, 0, 0, 0, 0);
            release_bank(1, 0);
            if (PREFETCH_EN == 0) begin
                tb_phase = PH_BANK_OP;
                issue_load_only(2, 0);
                wait_loader_ready(2, 0);
            end else begin
                wait_loader_ready(2, 0);
            end
            acquire_bank(2, 0);

            run_softmax_block(qb, 0);

            // PV0 + (ON) prefetch A/K1 during its window
            if (PREFETCH_EN != 0) begin
                run_pv_block(qb, 0, 1, 1, 1);
                wait_loader_ready(1, 1);
                acquire_bank(1, 1);
            end else begin
                run_pv_block(qb, 0, 0, 0, 0);
                tb_phase = PH_BANK_OP;
                issue_load_only(1, 1);
                wait_loader_ready(1, 1);
                acquire_bank(1, 1);
            end

            // QK1 + (ON) prefetch B/V1
            if (PREFETCH_EN != 0)
                run_qk_block(qb, 1, 1, 2, 1);
            else
                run_qk_block(qb, 1, 0, 0, 0);
            release_bank(1, 1);
            release_bank(0, qb);
            if (PREFETCH_EN == 0) begin
                tb_phase = PH_BANK_OP;
                issue_load_only(2, 1);
                wait_loader_ready(2, 1);
            end else begin
                wait_loader_ready(2, 1);
            end
            acquire_bank(2, 1);

            run_softmax_block(qb, 1);
            run_pv_block(qb, 1, 0, 0, 0);

            tb_phase = PH_CLEANUP;
            #1;
            if (q_state !== 2'd0 || a_state !== 2'd0 || b_state !== 2'd0 || pc_state !== 2'd0) begin
                $display("CHAIN_FAIL cycle=%0d module=tb_phase2_chain event=GROUP_END_STATE qb=%0d loader=%0d/%0d/%0d p=%0d",
                         cyc, qb, q_state, a_state, b_state, pc_state);
                $finish;
            end
        end
    endtask

    task load_fixture;
        integer a, l;
        begin
            tb_owns_sram = 1'b1;
            tb_en = 8'hff;
            for (a = 0; a < 1536; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = a + l;
                    tb_wdata[l*16 +: 16] = stimulus[a + l];
                end
                @(negedge clk);
            end
            tb_en = 8'h00;
            tb_owns_sram = 1'b0;
        end
    endtask

    integer i, keep;
    initial begin
        rst_n = 1'b0;
        loader_start = 1'b0;
        q_base_addr = Q_BASE; k_base_addr = K_BASE; v_base_addr = V_BASE;
        ext_stall = 1'b0;
        load_valid = 1'b0; load_kind = 2'd0; load_blk = 1'b0;
        use_valid = 1'b0; use_kind = 2'd0; use_blk = 1'b0;
        rel_valid = 1'b0; rel_kind = 2'd0; rel_blk = 1'b0;
        q_rd_req = 1'b0; q_rd_row = 5'd0; q_rd_tag = 1'b0;
        a_rd_req = 1'b0; a_rd_row = 5'd0; a_rd_tag = 1'b0;
        b_rd_req = 1'b0; b_rd_row = 5'd0; b_rd_tag = 1'b0;
        loader_err_clear = 1'b0; pc_err_clear = 1'b0;
        pc_fill_start_valid = 1'b0; pc_fill_tag = 2'd0;
        pc_wr_valid = 1'b0; pc_wr_row = 3'd0; pc_wr_data = 128'd0;
        pc_use_valid = 1'b0; pc_use_tag = 2'd0;
        pc_rel_valid = 1'b0; pc_rel_tag = 2'd0;
        pc_rd_req = 1'b0; pc_rd_col = 3'd0; pc_rd_tag = 2'd0;
        array_pause = 1'b0; array_cmd_valid = 1'b0; array_cmd_op = 1'b0;
        array_cmd_q_id = 1'b0; array_cmd_kv_id = 1'b0; array_cmd_f = 2'd0;
        array_in_valid = 1'b0; array_in_a_vec = 128'd0; array_in_b_vec = 128'd0;
        array_row_ready = 1'b0;
        sm_in_valid = 1'b0; sm_in_row_idx = 3'd0; sm_in_q_id = 1'b0;
        sm_in_kv_id = 1'b0; sm_in_s = 296'd0; sm_out_ready = 1'b0;
        tb_owns_sram = 1'b1; tb_en = 8'd0; tb_addr = 88'd0; tb_wdata = 128'd0;
        for (i = 0; i < 128; i = i + 1)
            score_buf[i] = 37'd0;

        // config: row_bp pause sm_bp ext_stall_mode stall_duration max_cycles r1 r2
        cfg_row_bp = 0; cfg_pause = 0; cfg_sm_bp = 0; cfg_ext_stall_mode = 0;
        cfg_stall_duration = 0; cfg_max_cycles = 200000; cfg_r1 = 0; cfg_r2 = 0;
        cfg_fd = $fopen("build/chain_cfg.txt", "r");
        if (cfg_fd == 0) begin
            $display("CHAIN_FAIL cannot open chain_cfg.txt");
            $finish;
        end
        cfg_rc = $fscanf(cfg_fd, "%d %d %d %d %d %d %d %d",
                         cfg_row_bp, cfg_pause, cfg_sm_bp, cfg_ext_stall_mode,
                         cfg_stall_duration, cfg_max_cycles, cfg_r1, cfg_r2);
        $fclose(cfg_fd);
        if (cfg_rc != 8) begin
            $display("CHAIN_FAIL bad chain_cfg.txt fields rc=%0d", cfg_rc);
            $finish;
        end

        $readmemh("build/q.mem", stimulus, 0, 511);
        $readmemh("build/k.mem", stimulus, 512, 1023);
        $readmemh("build/v.mem", stimulus, 1024, 1535);
        for (i = 0; i < 1536; i = i + 1) begin
            if ((^stimulus[i]) === 1'bx) begin
                $display("CHAIN_FAIL missing q/k/v word at %0d", i);
                $finish;
            end
        end

        scores_fd = $fopen("build/rtl_scores.csv", "w");
        rows_fd = $fopen("build/rtl_rows.csv", "w");
        pv_fd = $fopen("build/rtl_pv.csv", "w");
        tr_fd = $fopen("build/chain_trace.csv", "w");
        if (scores_fd == 0 || rows_fd == 0 || pv_fd == 0 || tr_fd == 0) begin
            $display("CHAIN_FAIL cannot open output files");
            $finish;
        end
        $fdisplay(scores_fd, "qb,kb,row,col,score_hex");
        $fdisplay(rows_fd, "qb,kv,row,m0,mfinal,alpha,bypass,d_block,s0,s1,s2,s3,s4,s5,s6,s7,p0,p1,p2,p3,p4,p5,p6,p7");
        $fdisplay(pv_fd, "qb,kb,f,row,col,u_hex");
        $fdisplay(tr_fd, "cycle,phase,array_busy,array_row_valid,array_out_op,array_out_qb,array_out_kv,array_out_f,array_in_ready,array_in_valid,array_row_ready,array_row_idx,sm_in_ready,sm_in_valid,sm_out_valid,sm_out_ready,loader_loading,loader_kind,loader_blk,loader_beat,loader_total_beats,ext_active,ext_stall,bank_q,bank_a,bank_b,bank_q_tag,bank_a_tag,bank_b_tag,p_state,p_tag,p_row_valid,p_wr_valid,tb_wait,pause,overlap_busy,overlap_compute");
`ifdef WAVE_CUT
        $dumpfile("build/wave_cut.vcd");
        $dumpvars(0, clk, rst_n, cyc, tb_phase,
            loader_start, loading, load_valid, load_ready, load_kind, load_blk, load_done_valid,
            ext_en, ext_stall, beat_r, q_state, a_state, b_state, q_tag, a_tag, b_tag, dbg_total_beats,
            use_valid, use_ready, rel_valid, rel_ready,
            array_cmd_valid, array_cmd_ready, array_cmd_op, array_cmd_q_id, array_cmd_kv_id, array_cmd_f,
            array_in_valid, array_in_ready, array_busy, array_pause,
            array_row_valid, array_row_ready, array_row_index,
            sm_in_valid, sm_in_ready, sm_in_kv_id, sm_out_valid, sm_out_ready, sm_out_kv_id,
            pc_fill_start_valid, pc_fill_start_ready, pc_wr_valid, pc_wr_ready, pc_wr_row,
            pc_use_valid, pc_use_ready, pc_rel_valid, pc_rel_ready, pc_state, pc_tag, pc_row_valid,
            pc_rd_req, pc_rd_ok, q_rd_req, q_rd_ok, a_rd_req, a_rd_ok, b_rd_req, b_rd_ok,
            m_overlap_busy, m_overlap_compute, m_wait_cycles);
`endif

        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        @(negedge clk);
        load_fixture;
        @(negedge clk);

        // Start latch: bases sampled on the rising edge.
        q_base_addr = Q_BASE; k_base_addr = K_BASE; v_base_addr = V_BASE;
        loader_start = 1'b1;
        @(negedge clk);
        loader_start = 1'b0;

        run_group(0);
        run_group(1);

        // Final checks
        if (!meas_done || end_cycle == 0) begin
            $display("CHAIN_FAIL cycle=%0d event=MISSING_END_HANDSHAKE start=%0d end=%0d", cyc, start_cycle, end_cycle);
            $finish;
        end
        if (dbg_total_beats !== 16'd320 || m_read_beats != 320) begin
            $display("CHAIN_FAIL cycle=%0d event=READ_BEATS loader=%0d measured=%0d expected=320",
                     cyc, dbg_total_beats, m_read_beats);
            $finish;
        end
        if (dbg_done_count !== 8'd10 || dbg_use_count !== 16'd10 || dbg_rel_count !== 16'd10) begin
            $display("CHAIN_FAIL cycle=%0d event=LOADER_COUNTS done=%0d use=%0d rel=%0d expected=10/10/10",
                     cyc, dbg_done_count, dbg_use_count, dbg_rel_count);
            $finish;
        end
        if (dbg_pc_fill_count !== 8'd4 || dbg_pc_wr_count !== 8'd32 ||
            dbg_pc_use_count !== 16'd4 || dbg_pc_rel_count !== 16'd4 || dbg_pc_rd_count !== 16'd128) begin
            $display("CHAIN_FAIL cycle=%0d event=P_COUNTS fill=%0d wr=%0d use=%0d rel=%0d rd=%0d expected=4/32/4/4/128",
                     cyc, dbg_pc_fill_count, dbg_pc_wr_count, dbg_pc_use_count, dbg_pc_rel_count, dbg_pc_rd_count);
            $finish;
        end
        if (qk_tx_count != 4 || pv_tx_count != 16 || gen_mac_total != 16384 ||
            qk_mac_total != 8192 || pv_mac_total != 8192) begin
            $display("CHAIN_FAIL cycle=%0d event=MAC_TOTALS qk_tx=%0d pv_tx=%0d gen=%0d qk=%0d pv=%0d expected=4/16/16384/8192/8192",
                     cyc, qk_tx_count, pv_tx_count, gen_mac_total, qk_mac_total, pv_mac_total);
            $finish;
        end
        if (scores_exported != 256 || softmax_rows_exported != 32 || pv_exported != 1024) begin
            $display("CHAIN_FAIL cycle=%0d event=EXPORT_COUNTS scores=%0d rows=%0d pv=%0d expected=256/32/1024",
                     cyc, scores_exported, softmax_rows_exported, pv_exported);
            $finish;
        end
        if (m_cmd_fire != 20 || m_input_accept != 256 || m_row_handshakes != 160) begin
            $display("CHAIN_FAIL cycle=%0d event=ARRAY_COUNTS cmd=%0d in=%0d rows=%0d expected=20/256/160",
                     cyc, m_cmd_fire, m_input_accept, m_row_handshakes);
            $finish;
        end
        if (m_input_gap != 0) begin
            $display("CHAIN_FAIL cycle=%0d event=INPUT_GAPS count=%0d expected=0", cyc, m_input_gap);
            $finish;
        end
        if (m_read_q != 64 || m_read_k != 128 || m_read_v != 128) begin
            $display("CHAIN_FAIL cycle=%0d event=READ_KINDS q=%0d k=%0d v=%0d expected=64/128/128",
                     cyc, m_read_q, m_read_k, m_read_v);
            $finish;
        end

        sum_fd = $fopen("build/chain_summary.txt", "w");
        $fdisplay(sum_fd, "exp_mode=%0d", EXP_MODE_P);
        $fdisplay(sum_fd, "prefetch_en=%0d", PREFETCH_EN);
        $fdisplay(sum_fd, "cfg_row_bp=%0d", cfg_row_bp);
        $fdisplay(sum_fd, "cfg_pause=%0d", cfg_pause);
        $fdisplay(sum_fd, "cfg_sm_bp=%0d", cfg_sm_bp);
        $fdisplay(sum_fd, "cfg_ext_stall_mode=%0d", cfg_ext_stall_mode);
        $fdisplay(sum_fd, "cfg_stall_duration=%0d", cfg_stall_duration);
        $fdisplay(sum_fd, "start_cycle=%0d", start_cycle);
        $fdisplay(sum_fd, "end_cycle=%0d", end_cycle);
        $fdisplay(sum_fd, "total_cycles=%0d", end_cycle - start_cycle + 1);
        $fdisplay(sum_fd, "first_output_cycle=%0d", first_output_cycle);
        $fdisplay(sum_fd, "first_output_rel=%0d", first_output_cycle - start_cycle + 1);
        $fdisplay(sum_fd, "read_beats_total=%0d", m_read_beats);
        $fdisplay(sum_fd, "read_q=%0d", m_read_q);
        $fdisplay(sum_fd, "read_k=%0d", m_read_k);
        $fdisplay(sum_fd, "read_v=%0d", m_read_v);
        $fdisplay(sum_fd, "overlap_busy_cycles=%0d", m_overlap_busy);
        $fdisplay(sum_fd, "overlap_compute_cycles=%0d", m_overlap_compute);
        $fdisplay(sum_fd, "wait_cycles=%0d", m_wait_cycles);
        $fdisplay(sum_fd, "ext_stall_cycles=%0d", m_ext_stall_cycles);
        $fdisplay(sum_fd, "array_cmd_fire=%0d", m_cmd_fire);
        $fdisplay(sum_fd, "array_input_accept=%0d", m_input_accept);
        $fdisplay(sum_fd, "array_input_gap_cycles=%0d", m_input_gap);
        $fdisplay(sum_fd, "array_row_handshakes=%0d", m_row_handshakes);
        $fdisplay(sum_fd, "array_row_valid_cycles=%0d", m_row_valid_cycles);
        $fdisplay(sum_fd, "array_pause_cycles=%0d", m_array_pause_cycles);
        $fdisplay(sum_fd, "row_bp_cycles=%0d", m_row_bp_cycles);
        $fdisplay(sum_fd, "sm_bp_cycles=%0d", m_sm_bp_cycles);
        $fdisplay(sum_fd, "qk_tx=%0d", qk_tx_count);
        $fdisplay(sum_fd, "pv_tx=%0d", pv_tx_count);
        $fdisplay(sum_fd, "qk_mac=%0d", qk_mac_total);
        $fdisplay(sum_fd, "pv_mac=%0d", pv_mac_total);
        $fdisplay(sum_fd, "gen_mac=%0d", gen_mac_total);
        $fdisplay(sum_fd, "scores_exported=%0d", scores_exported);
        $fdisplay(sum_fd, "softmax_rows_exported=%0d", softmax_rows_exported);
        $fdisplay(sum_fd, "pv_exported=%0d", pv_exported);
        $fdisplay(sum_fd, "loader_done_count=%0d", dbg_done_count);
        $fdisplay(sum_fd, "loader_use_count=%0d", dbg_use_count);
        $fdisplay(sum_fd, "loader_rel_count=%0d", dbg_rel_count);
        $fdisplay(sum_fd, "p_fill_count=%0d", dbg_pc_fill_count);
        $fdisplay(sum_fd, "p_wr_count=%0d", dbg_pc_wr_count);
        $fdisplay(sum_fd, "p_use_count=%0d", dbg_pc_use_count);
        $fdisplay(sum_fd, "p_rel_count=%0d", dbg_pc_rel_count);
        $fdisplay(sum_fd, "p_rd_count=%0d", dbg_pc_rd_count);
        $fdisplay(sum_fd, "errors=%0d", 0);
        $fclose(sum_fd);
        $fclose(scores_fd);
        $fclose(rows_fd);
        $fclose(pv_fd);
        $fclose(tr_fd);
`ifdef WAVE_CUT
        $dumpflush;
`endif
        $display("CHAIN_PASS exp_mode=%0d prefetch=%0d start=%0d end=%0d total=%0d overlap_busy=%0d overlap_compute=%0d wait=%0d first_out=%0d mac=%0d",
                 EXP_MODE_P, PREFETCH_EN, start_cycle, end_cycle, end_cycle - start_cycle + 1,
                 m_overlap_busy, m_overlap_compute, m_wait_cycles,
                 first_output_cycle - start_cycle + 1, gen_mac_total);
        $finish;
    end
endmodule
