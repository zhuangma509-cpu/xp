`timescale 1ns/1ps
// Phase-2 loader + Q/A/B cache testbench.
// Compile with -DPREFETCH=0 or -DPREFETCH=1.
// Files in working directory:
//   priv_sram.hex : 2048 private 16-bit words loaded into official simple_sram_8port
// Outputs:
//   loader_trace.csv, loader_events.csv, loader_summary.txt
module tb_loader_cache;
`ifndef PREFETCH
`define PREFETCH 1
`endif
    localparam PREFETCH_EN = `PREFETCH;
    localparam Q_BASE = 11'd128;
    localparam K_BASE = 11'd640;
    localparam V_BASE = 11'd1152;
    localparam DEPTH = 2048;

    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg rst_n;
    reg start;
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
    wire err_valid;
    wire [4:0] err_code;
    wire [1:0] err_kind;
    wire err_tag;
    wire [4:0] err_row;
    wire [7:0] err_count;
    reg err_clear;

    phase2_loader #(
        .ADDR_W(11), .DEPTH(2048), .ENABLE_PREFETCH(`PREFETCH)
    ) dut (
        .clk(clk), .rst_n(rst_n), .start(start),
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
        .err_valid(err_valid), .err_code(err_code), .err_kind(err_kind),
        .err_tag(err_tag), .err_row(err_row), .err_count(err_count),
        .err_clear(err_clear)
    );

    // Official SRAM fixture (write mode used only by TB fixture loader before test).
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

    reg [15:0] priv [0:DEPTH-1];

    function [127:0] exp_q_row;
        input integer qb;
        input integer h;
        integer lane;
        begin
            exp_q_row = 128'd0;
            for (lane = 0; lane < 8; lane = lane + 1)
                exp_q_row[lane*16 +: 16] = priv[Q_BASE + 256*qb + 32*lane + h];
        end
    endfunction

    function [127:0] exp_a_row;
        input integer kb;
        input integer h;
        integer lane;
        begin
            exp_a_row = 128'd0;
            for (lane = 0; lane < 8; lane = lane + 1)
                exp_a_row[lane*16 +: 16] = priv[K_BASE + 256*kb + 32*lane + h];
        end
    endfunction

    function [127:0] exp_b_row;
        input integer kb;
        input integer row;
        integer lane;
        begin
            exp_b_row = 128'd0;
            for (lane = 0; lane < 8; lane = lane + 1)
                exp_b_row[lane*16 +: 16] = priv[V_BASE + 256*kb + 8*row + lane];
        end
    endfunction

    function integer exp_addr_i;
        input integer kind;
        input integer blk;
        input integer beat;
        input integer lane;
        integer s;
        begin
            if (kind == 2)
                s = V_BASE + 256*blk + 8*beat + lane;
            else if (kind == 0)
                s = Q_BASE + 256*blk + 32*lane + beat;
            else
                s = K_BASE + 256*blk + 32*lane + beat;
            exp_addr_i = s;
        end
    endfunction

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

    integer cyc = 0;
    integer tr_fd, ev_fd;
    integer errors = 0;
    integer fixture_loading = 0;
    integer main_active = 0;
    integer trace_main = 0;
    integer start_cycle = 0;
    integer end_cycle = 0;
    integer main_beats = 0;
    integer main_stalls = 0;
    integer main_overlap = 0;
    integer main_consumer_cycles = 0;
    integer q_read_cycles = 0;
    integer a_read_cycles = 0;
    integer b_read_cycles = 0;
    integer global_valid_beats = 0;
    integer global_stall_cycles = 0;
    integer main_done_events = 0;
    integer main_use_events = 0;
    integer main_rel_events = 0;
    integer main_ev_idx = 0;
    integer main_load_idx = 0;
    integer main_done_idx = 0;
    integer init_wait_total = 0;
    integer prefetch_wait_total = 0;
    integer last_waits = 0;
    integer delayed_wait = 0;
    integer delayed_stall_snapshot = 0;
    integer delayed_beats_snapshot = 0;
    integer negative_tests = 0;
    integer tx_valid_beats = 0;
    integer tx_expect = -1;
    integer expect_ready_kind = -1;
    integer expect_ready_tag = 0;

    reg [1:0] exp_ev_kind [0:19];
    reg exp_ev_tag [0:19];
    reg [1:0] exp_load_kind [0:9];
    reg exp_load_tag [0:9];

    // ext_stall controller (driven only here)
    integer stall_mode = 0;
    integer stall_left = 0;
    reg prev_loading = 0;
    always @(negedge clk) begin
        if (stall_mode == 1) begin
            ext_stall = loading && ((cyc % 3) != 0);
        end else if (stall_mode == 2) begin
            if (loading && !prev_loading)
                stall_left = 30;
            if (loading && (stall_left > 0)) begin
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

    reg consumer_active = 1'b0;

    // Posedge monitor: addresses, raw data, bank state, last write, consumption events.
    integer lane_i, exp_a, got_a, got_raw, exp_raw, ov_i, g_i;
    reg [10:0] got_addr;
    reg [15:0] got_word;
    always @(posedge clk) begin
        cyc = cyc + 1;
        if (rst_n && !tb_owns_sram) begin
            // state/tag legality and expected event checks
            if (main_active && err_valid) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=PROTO err_code=%0d err_kind=%0d err_tag=%0d err_row=%0d raw_count=%0d",
                         cyc, err_code, err_kind, err_tag, err_row, err_count);
                $finish;
            end
            if (loading && ext_stall) begin
                global_stall_cycles = global_stall_cycles + 1;
                if (main_active) main_stalls = main_stalls + 1;
                if (ext_en !== 8'h00) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=STALL_EN_NOT_ZERO ext_en=%h", cyc, ext_en);
                    $finish;
                end
            end
            if (main_active && loading && !ext_stall && (ext_en === 8'h00)) begin
                got_a = exp_addr_i(load_kind_r, load_blk_r, beat_r, 3);
                if (got_a < DEPTH) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EN_LOW_WITH_VALID_ADDR addr=%0d kind=%0d tag=%0d beat=%0d raw=00 expected=ff",
                             cyc, got_a, load_kind_r, load_blk_r, beat_r);
                    $finish;
                end
            end
            if (ext_en !== 8'h00) begin
                if (ext_en !== 8'hff) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=PARTIAL_EN ext_en=%h expected=ff", cyc, ext_en);
                    $finish;
                end
                if (!loading || ext_stall) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EXT_EN_WHEN_INACTIVE loading=%0d stall=%0d", cyc, loading, ext_stall);
                    $finish;
                end
                if (expect_ready_kind >= 0) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=BANK_READY_BEFORE_LAST_WRITE kind=%0d tag=%0d", cyc, expect_ready_kind, expect_ready_tag);
                    $finish;
                end
                if (get_state(load_kind_r) != 1) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=LOAD_BANK_NOT_LOADING kind=%0d tag=%0d state=%0d expected=1",
                             cyc, load_kind_r, load_blk_r, get_state(load_kind_r));
                    $finish;
                end
                if (get_tag(load_kind_r) != load_blk_r) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=LOAD_TAG_MISMATCH kind=%0d tag=%0d got_tag=%0d",
                             cyc, load_kind_r, load_blk_r, get_tag(load_kind_r));
                    $finish;
                end
                if (beat_r != tx_valid_beats) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=BEAT_ORDER kind=%0d tag=%0d beat=%0d expected_beat=%0d raw=%0d",
                             cyc, load_kind_r, load_blk_r, beat_r, tx_valid_beats, beat_r);
                    $finish;
                end
                global_valid_beats = global_valid_beats + 1;
                tx_valid_beats = tx_valid_beats + 1;
                if (main_active) main_beats = main_beats + 1;
                if (main_active && consumer_active) main_overlap = main_overlap + 1;
                if (trace_main) begin
                    tx_valid_beats = tx_valid_beats; // keep count
                end
                for (lane_i = 0; lane_i < 8; lane_i = lane_i + 1) begin
                    got_addr = ext_addr[lane_i*11 +: 11];
                    exp_a = exp_addr_i(load_kind_r, load_blk_r, beat_r, lane_i);
                    got_word = sram_rdata[lane_i*16 +: 16];
                    exp_raw = priv[exp_a];
                    if (got_addr !== exp_a) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=ADDR_MISMATCH kind=%0d tag=%0d beat=%0d lane=%0d raw=%0d expected=%0d",
                                 cyc, load_kind_r, load_blk_r, beat_r, lane_i, got_addr, exp_a);
                        $finish;
                    end
                    if (got_addr >= DEPTH) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=ADDR_RANGE kind=%0d tag=%0d beat=%0d lane=%0d raw=%0d expected_max=%0d",
                                 cyc, load_kind_r, load_blk_r, beat_r, lane_i, got_addr, DEPTH-1);
                        $finish;
                    end
                    if (got_word !== exp_raw) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=RAW_MISMATCH kind=%0d tag=%0d beat=%0d lane=%0d raw=%04x expected=%04x",
                                 cyc, load_kind_r, load_blk_r, beat_r, lane_i, got_word, exp_raw);
                        $finish;
                    end
                    if (trace_main)
                        $fdisplay(tr_fd, "%0d,%0d,%0d,%0d,%0d,%0d,%04x,%0d,%0d",
                                  cyc, load_kind_r, load_blk_r, beat_r, lane_i, got_addr,
                                  got_word, consumer_active, (consumer_active ? 1 : 0));
                end
                if (beat_r == 5'd31) begin
                    expect_ready_kind = load_kind_r;
                    expect_ready_tag = load_blk_r;
                    tx_valid_beats = 0;
                end
                if (tx_valid_beats > 32) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=TOO_MANY_BEATS count=%0d", cyc, tx_valid_beats);
                    $finish;
                end
            end
            if (main_active && consumer_active) begin
                main_consumer_cycles = main_consumer_cycles + 1;
                if (q_rd_req && !q_rd_ok) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=ILLEGAL_Q_READ tag=%0d row=%0d raw=%h expected=ok", cyc, q_rd_tag, q_rd_row, q_rd_data);
                    $finish;
                end
                if (a_rd_req && !a_rd_ok) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=ILLEGAL_A_READ tag=%0d row=%0d raw=%h expected=ok", cyc, a_rd_tag, a_rd_row, a_rd_data);
                    $finish;
                end
                if (b_rd_req && !b_rd_ok) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=ILLEGAL_B_READ tag=%0d row=%0d raw=%h expected=ok", cyc, b_rd_tag, b_rd_row, b_rd_data);
                    $finish;
                end
            end
            if (main_active) begin
                if (q_rd_req && q_rd_ok) q_read_cycles = q_read_cycles + 1;
                if (a_rd_req && a_rd_ok) a_read_cycles = a_read_cycles + 1;
                if (b_rd_req && b_rd_ok) b_read_cycles = b_read_cycles + 1;
            end
            // load command acceptance / events
            if (load_valid && load_ready) begin
                if (get_state(load_kind) != 0) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=LOAD_CMD_NOT_EMPTY kind=%0d tag=%0d state=%0d",
                             cyc, load_kind, load_blk, get_state(load_kind));
                    $finish;
                end
                if (main_active) begin
                    if (main_load_idx >= 10 ||
                        load_kind !== exp_load_kind[main_load_idx] ||
                        load_blk !== exp_load_tag[main_load_idx]) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=LOAD_ORDER idx=%0d raw_kind=%0d raw_tag=%0d expected_kind=%0d expected_tag=%0d",
                                 cyc, main_load_idx, load_kind, load_blk,
                                 exp_load_kind[main_load_idx], exp_load_tag[main_load_idx]);
                        $finish;
                    end
                    main_load_idx = main_load_idx + 1;
                    $fdisplay(ev_fd, "%0d,LOAD_CMD,%0d,%0d", cyc, load_kind, load_blk);
                end
            end
            if (load_done_valid) begin
                if (main_active) begin
                    if (main_done_idx >= 10 ||
                        load_done_kind !== exp_load_kind[main_done_idx] ||
                        load_done_blk !== exp_load_tag[main_done_idx]) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=DONE_ORDER idx=%0d raw_kind=%0d raw_tag=%0d expected_kind=%0d expected_tag=%0d",
                                 cyc, main_done_idx, load_done_kind, load_done_blk,
                                 exp_load_kind[main_done_idx], exp_load_tag[main_done_idx]);
                        $finish;
                    end
                    main_done_idx = main_done_idx + 1;
                    main_done_events = main_done_events + 1;
                    $fdisplay(ev_fd, "%0d,LOAD_DONE,%0d,%0d", cyc, load_done_kind, load_done_blk);
                end
            end
            if (use_valid && use_ready) begin
                if (main_active) begin
                    if (main_ev_idx >= 20 ||
                        use_kind !== exp_ev_kind[main_ev_idx] ||
                        use_blk !== exp_ev_tag[main_ev_idx]) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EVENT_ORDER idx=%0d event=USE raw_kind=%0d raw_tag=%0d expected_kind=%0d expected_tag=%0d",
                                 cyc, main_ev_idx, use_kind, use_blk,
                                 exp_ev_kind[main_ev_idx], exp_ev_tag[main_ev_idx]);
                        $finish;
                    end
                    main_ev_idx = main_ev_idx + 1;
                    main_use_events = main_use_events + 1;
                    $fdisplay(ev_fd, "%0d,USE,%0d,%0d", cyc, use_kind, use_blk);
                end
            end
            if (rel_valid && rel_ready) begin
                if (main_active) begin
                    if (main_ev_idx >= 20 ||
                        rel_kind !== exp_ev_kind[main_ev_idx] ||
                        rel_blk !== exp_ev_tag[main_ev_idx]) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EVENT_ORDER idx=%0d event=REL raw_kind=%0d raw_tag=%0d expected_kind=%0d expected_tag=%0d",
                                 cyc, main_ev_idx, rel_kind, rel_blk,
                                 exp_ev_kind[main_ev_idx], exp_ev_tag[main_ev_idx]);
                        $finish;
                    end
                    main_ev_idx = main_ev_idx + 1;
                    main_rel_events = main_rel_events + 1;
                    $fdisplay(ev_fd, "%0d,REL,%0d,%0d", cyc, rel_kind, rel_blk);
                end
            end
            if (start && main_active && start_cycle == 0) begin
                start_cycle = cyc;
            end
        end
    end

    // Negedge monitor: READY published only after last write, bank tags legal.
    always @(negedge clk) begin
        if (rst_n && !tb_owns_sram) begin
            if (expect_ready_kind >= 0) begin
                if (get_state(expect_ready_kind) != 2) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=READY_NOT_PUBLISHED kind=%0d tag=%0d state=%0d",
                             cyc, expect_ready_kind, expect_ready_tag, get_state(expect_ready_kind));
                    $finish;
                end
                if (get_tag(expect_ready_kind) != expect_ready_tag) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=READY_TAG kind=%0d tag=%0d got_tag=%0d",
                             cyc, expect_ready_kind, expect_ready_tag, get_tag(expect_ready_kind));
                    $finish;
                end
                expect_ready_kind = -1;
            end
            if (q_state == 0 && q_tag !== 1'b0) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EMPTY_TAG_Q raw=%0d expected=0", cyc, q_tag);
                $finish;
            end
            if (a_state == 0 && a_tag !== 1'b0) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EMPTY_TAG_A raw=%0d expected=0", cyc, a_tag);
                $finish;
            end
            if (b_state == 0 && b_tag !== 1'b0) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=EMPTY_TAG_B raw=%0d expected=0", cyc, b_tag);
                $finish;
            end
            if (main_active && err_valid) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=PROTO_N err_code=%0d err_kind=%0d err_tag=%0d err_row=%0d count=%0d",
                         cyc, err_code, err_kind, err_tag, err_row, err_count);
                $finish;
            end
        end
        // consumer_active is cleared by tasks at an idle negedge
    end

    task load_fixture;
        integer a, l;
        begin
            tb_owns_sram = 1'b1;
            tb_en = 8'hff;
            for (a = 0; a < DEPTH; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = a + l;
                    tb_wdata[l*16 +: 16] = priv[a + l];
                end
                @(negedge clk);
            end
            tb_en = 8'h00;
            tb_owns_sram = 1'b0;
        end
    endtask

    task reset_dut;
        begin
            rst_n = 1'b0;
            start = 1'b0;
            load_valid = 1'b0;
            use_valid = 1'b0;
            rel_valid = 1'b0;
            q_rd_req = 1'b0; a_rd_req = 1'b0; b_rd_req = 1'b0;
            err_clear = 1'b0;
            stall_mode = 0;
            ext_stall = 1'b0;
            tx_expect = -1;
            tx_valid_beats = 0;
            expect_ready_kind = -1;
            repeat (3) @(negedge clk);
            rst_n = 1'b1;
            @(negedge clk);
        end
    endtask

    task start_dut;
        input integer qb, kb, vb;
        begin
            q_base_addr = qb;
            k_base_addr = kb;
            v_base_addr = vb;
            start = 1'b1;
            @(negedge clk);
            start = 1'b0;
        end
    endtask

    task cmd_load;
        input integer k, b;
        begin
            load_kind = k;
            load_blk = b;
            #1;
            if (!load_ready) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CMD_LOAD_NOT_READY kind=%0d tag=%0d loading=%0d q=%0d a=%0d b=%0d",
                         cyc, k, b, loading, q_state, a_state, b_state);
                $finish;
            end
            load_valid = 1'b1;
            @(negedge clk);
            load_valid = 1'b0;
        end
    endtask

    task raw_load;
        input integer k, b;
        begin
            load_kind = k;
            load_blk = b;
            #1;
            load_valid = 1'b1;
            @(negedge clk);
            load_valid = 1'b0;
        end
    endtask

    task cmd_use;
        input integer k, b;
        begin
            use_kind = k;
            use_blk = b;
            #1;
            if (!use_ready) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CMD_USE_NOT_READY kind=%0d tag=%0d states=%0d/%0d/%0d",
                         cyc, k, b, q_state, a_state, b_state);
                $finish;
            end
            use_valid = 1'b1;
            @(negedge clk);
            use_valid = 1'b0;
        end
    endtask

    task raw_use;
        input integer k, b;
        begin
            use_kind = k;
            use_blk = b;
            #1;
            use_valid = 1'b1;
            @(negedge clk);
            use_valid = 1'b0;
        end
    endtask

    task cmd_rel;
        input integer k, b;
        begin
            rel_kind = k;
            rel_blk = b;
            #1;
            if (!rel_ready) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CMD_REL_NOT_READY kind=%0d tag=%0d states=%0d/%0d/%0d",
                         cyc, k, b, q_state, a_state, b_state);
                $finish;
            end
            rel_valid = 1'b1;
            @(negedge clk);
            rel_valid = 1'b0;
        end
    endtask

    task raw_rel;
        input integer k, b;
        begin
            rel_kind = k;
            rel_blk = b;
            #1;
            rel_valid = 1'b1;
            @(negedge clk);
            rel_valid = 1'b0;
        end
    endtask

    task wait_ready;
        input integer k, b;
        integer guard;
        begin
            guard = 0;
            last_waits = 0;
            while (!((get_state(k) == 2) && (get_tag(k) == b))) begin
                @(negedge clk);
                last_waits = last_waits + 1;
                guard = guard + 1;
                if (guard > 200) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=WAIT_TIMEOUT kind=%0d tag=%0d state=%0d got_tag=%0d",
                             cyc, k, b, get_state(k), get_tag(k));
                    $finish;
                end
            end
        end
    endtask

    task consume_qk;
        input integer qb, kb;
        integer h;
        begin
            for (h = 0; h < 32; h = h + 1) begin
                q_rd_req = 1'b1; q_rd_row = h; q_rd_tag = qb;
                a_rd_req = 1'b1; a_rd_row = h; a_rd_tag = kb;
                consumer_active = 1'b1;
                #1;
                if (!q_rd_ok || !a_rd_ok) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CONSUME_QK_NOT_OK qb=%0d kb=%0d h=%0d q_ok=%0d a_ok=%0d q_tag=%0d a_tag=%0d",
                             cyc, qb, kb, h, q_rd_ok, a_rd_ok, q_tag, a_tag);
                    $finish;
                end
                if (q_rd_data !== exp_q_row(qb, h)) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CONSUME_Q_DATA qb=%0d row=%0d raw=%032x expected=%032x",
                             cyc, qb, h, q_rd_data, exp_q_row(qb, h));
                    $finish;
                end
                if (a_rd_data !== exp_a_row(kb, h)) begin
                    $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CONSUME_A_DATA kb=%0d row=%0d raw=%032x expected=%032x",
                             cyc, kb, h, a_rd_data, exp_a_row(kb, h));
                    $finish;
                end
                @(negedge clk);
            end
            q_rd_req = 1'b0; a_rd_req = 1'b0; consumer_active = 1'b0;
        end
    endtask

    task consume_pv;
        input integer qb, kb;
        integer f, h, row;
        begin
            for (f = 0; f < 4; f = f + 1) begin
                for (h = 0; h < 8; h = h + 1) begin
                    row = 4*h + f;
                    b_rd_req = 1'b1; b_rd_row = row; b_rd_tag = kb;
                    consumer_active = 1'b1;
                    #1;
                    if (!b_rd_ok) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CONSUME_PV_NOT_OK qb=%0d kb=%0d f=%0d h=%0d b_ok=%0d b_tag=%0d",
                                 cyc, qb, kb, f, h, b_rd_ok, b_tag);
                        $finish;
                    end
                    if (b_rd_data !== exp_b_row(kb, row)) begin
                        $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CONSUME_B_DATA kb=%0d f=%0d h=%0d row=%0d raw=%032x expected=%032x",
                                 cyc, kb, f, h, row, b_rd_data, exp_b_row(kb, row));
                        $finish;
                    end
                    @(negedge clk);
                end
            end
            b_rd_req = 1'b0; consumer_active = 1'b0;
        end
    endtask

    task expect_err;
        input integer code, id;
        begin
            if (!err_valid || (err_code !== code)) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=NEG_ERR id=%0d expected_code=%0d got_valid=%0d got_code=%0d got_kind=%0d got_tag=%0d got_row=%0d",
                         cyc, id, code, err_valid, err_code, err_kind, err_tag, err_row);
                $finish;
            end else begin
                negative_tests = negative_tests + 1;
                $display("NEG_LOADER_OK id=%0d code=%0d cycle=%0d kind=%0d tag=%0d row=%0d",
                         id, code, cyc, err_kind, err_tag, err_row);
            end
        end
    endtask

    integer g, qb_i, tmp, guard, neg_id, sum_fd, i;
    integer a, l;
    initial begin
        rst_n = 1'b0;
        start = 1'b0;
        q_base_addr = Q_BASE; k_base_addr = K_BASE; v_base_addr = V_BASE;
        ext_stall = 1'b0;
        load_valid = 1'b0; load_kind = 2'd0; load_blk = 1'b0;
        use_valid = 1'b0; use_kind = 2'd0; use_blk = 1'b0;
        rel_valid = 1'b0; rel_kind = 2'd0; rel_blk = 1'b0;
        q_rd_req = 1'b0; q_rd_row = 5'd0; q_rd_tag = 1'b0;
        a_rd_req = 1'b0; a_rd_row = 5'd0; a_rd_tag = 1'b0;
        b_rd_req = 1'b0; b_rd_row = 5'd0; b_rd_tag = 1'b0;
        err_clear = 1'b0;
        tb_owns_sram = 1'b1; tb_en = 8'd0; tb_addr = 88'd0; tb_wdata = 128'd0;
        consumer_active = 1'b0;
        tx_expect = -1;

        // expected sequences for main test
        for (g = 0; g < 2; g = g + 1) begin
            exp_ev_kind[g*10+0] = 2'd0; exp_ev_tag[g*10+0] = g;
            exp_ev_kind[g*10+1] = 2'd1; exp_ev_tag[g*10+1] = 1'b0;
            exp_ev_kind[g*10+2] = 2'd1; exp_ev_tag[g*10+2] = 1'b0;
            exp_ev_kind[g*10+3] = 2'd2; exp_ev_tag[g*10+3] = 1'b0;
            exp_ev_kind[g*10+4] = 2'd2; exp_ev_tag[g*10+4] = 1'b0;
            exp_ev_kind[g*10+5] = 2'd1; exp_ev_tag[g*10+5] = 1'b1;
            exp_ev_kind[g*10+6] = 2'd1; exp_ev_tag[g*10+6] = 1'b1;
            exp_ev_kind[g*10+7] = 2'd0; exp_ev_tag[g*10+7] = g;
            exp_ev_kind[g*10+8] = 2'd2; exp_ev_tag[g*10+8] = 1'b1;
            exp_ev_kind[g*10+9] = 2'd2; exp_ev_tag[g*10+9] = 1'b1;
            exp_load_kind[g*5+0] = 2'd0; exp_load_tag[g*5+0] = g;
            exp_load_kind[g*5+1] = 2'd1; exp_load_tag[g*5+1] = 1'b0;
            exp_load_kind[g*5+2] = 2'd2; exp_load_tag[g*5+2] = 1'b0;
            exp_load_kind[g*5+3] = 2'd1; exp_load_tag[g*5+3] = 1'b1;
            exp_load_kind[g*5+4] = 2'd2; exp_load_tag[g*5+4] = 1'b1;
        end

        $readmemh("build/priv_sram.hex", priv);
        for (i = 0; i < DEPTH; i = i + 1) begin
            if ((^priv[i]) === 1'bx) begin
                $display("LOADER_FAIL missing private SRAM word at %0d", i);
                $finish;
            end
        end
        tr_fd = $fopen("build/loader_trace.csv", "w");
        ev_fd = $fopen("build/loader_events.csv", "w");
        if (tr_fd == 0 || ev_fd == 0) begin
            $display("LOADER_FAIL cannot open trace files");
            $finish;
        end
        $fdisplay(tr_fd, "cycle,kind,blk,beat,lane,addr,data_hex,consumer_active,overlap");
        $fdisplay(ev_fd, "cycle,event,kind,tag");

        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        @(negedge clk);
        fixture_loading = 1;
        load_fixture;
        fixture_loading = 0;
        @(negedge clk);

        // ---------------- Main clean prefetch ON/OFF test ----------------
        main_active = 1;
        trace_main = 1;
        q_base_addr = Q_BASE; k_base_addr = K_BASE; v_base_addr = V_BASE;
        start = 1'b1;
        @(negedge clk);
        start = 1'b0;

        for (qb_i = 0; qb_i < 2; qb_i = qb_i + 1) begin
            // init Q(qb) then A(k0)
            cmd_load(0, qb_i);
            wait_ready(0, qb_i);
            init_wait_total = init_wait_total + last_waits;
            cmd_load(1, 0);
            wait_ready(1, 0);
            init_wait_total = init_wait_total + last_waits;
            cmd_use(0, qb_i);
            cmd_use(1, 0);

            // QK0 window + B/V0
            if (PREFETCH_EN != 0) begin
                cmd_load(2, 0);
                consume_qk(qb_i, 0);
                cmd_rel(1, 0);
                wait_ready(2, 0);
                prefetch_wait_total = prefetch_wait_total + last_waits;
            end else begin
                consume_qk(qb_i, 0);
                cmd_rel(1, 0);
                cmd_load(2, 0);
                wait_ready(2, 0);
                prefetch_wait_total = prefetch_wait_total + last_waits;
            end
            cmd_use(2, 0);

            // PV0 window + A/K1
            if (PREFETCH_EN != 0) begin
                cmd_load(1, 1);
                consume_pv(qb_i, 0);
                cmd_rel(2, 0);
                wait_ready(1, 1);
                prefetch_wait_total = prefetch_wait_total + last_waits;
            end else begin
                consume_pv(qb_i, 0);
                cmd_rel(2, 0);
                cmd_load(1, 1);
                wait_ready(1, 1);
                prefetch_wait_total = prefetch_wait_total + last_waits;
            end
            cmd_use(1, 1);

            // QK1 window + B/V1
            if (PREFETCH_EN != 0) begin
                cmd_load(2, 1);
                consume_qk(qb_i, 1);
                cmd_rel(1, 1);
                cmd_rel(0, qb_i);
                wait_ready(2, 1);
                prefetch_wait_total = prefetch_wait_total + last_waits;
            end else begin
                consume_qk(qb_i, 1);
                cmd_rel(1, 1);
                cmd_rel(0, qb_i);
                cmd_load(2, 1);
                wait_ready(2, 1);
                prefetch_wait_total = prefetch_wait_total + last_waits;
            end
            cmd_use(2, 1);

            // PV1 window: no cross-Q prefetch
            consume_pv(qb_i, 1);
            cmd_rel(2, 1);
            #1;
            if (q_state != 0 || a_state != 0 || b_state != 0) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=GROUP_END_NOT_EMPTY qb=%0d states=%0d/%0d/%0d",
                         cyc, qb_i, q_state, a_state, b_state);
                $finish;
            end
        end

        end_cycle = cyc;
        main_active = 0;
        trace_main = 0;
        if (main_ev_idx != 20 || main_load_idx != 10 || main_done_idx != 10) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=MAIN_COUNTS ev=%0d load=%0d done=%0d expected=20/10/10",
                     cyc, main_ev_idx, main_load_idx, main_done_idx);
            $finish;
        end
        if (main_beats != 320) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=MAIN_BEATS beats=%0d expected=320", cyc, main_beats);
            $finish;
        end
        if (main_consumer_cycles != 256) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=CONSUMER_CYCLES got=%0d expected=256", cyc, main_consumer_cycles);
            $finish;
        end
        if (PREFETCH_EN != 0 && main_overlap != 192) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=OVERLAP_ON got=%0d expected=192", cyc, main_overlap);
            $finish;
        end
        if (PREFETCH_EN == 0 && main_overlap != 0) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=OVERLAP_OFF got=%0d expected=0", cyc, main_overlap);
            $finish;
        end
        if (PREFETCH_EN != 0 && prefetch_wait_total != 0) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=PREFETCH_WAIT_ON got=%0d expected=0", cyc, prefetch_wait_total);
            $finish;
        end
        if (PREFETCH_EN == 0 && prefetch_wait_total < 192) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=PREFETCH_WAIT_OFF got=%0d expected>=192", cyc, prefetch_wait_total);
            $finish;
        end
        if (q_read_cycles != 128 || a_read_cycles != 128 || b_read_cycles != 128) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=READ_COUNTS q=%0d a=%0d b=%0d expected=128/128/128",
                     cyc, q_read_cycles, a_read_cycles, b_read_cycles);
            $finish;
        end
        $display("LOADER_MAIN_DONE beats=%0d overlap=%0d init_wait=%0d prefetch_wait=%0d main_cycles=%0d",
                 main_beats, main_overlap, init_wait_total, prefetch_wait_total, end_cycle - start_cycle + 1);

        // ---------------- Delayed K1 test (wait without stale K0 read) ----------------
        reset_dut;
        start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0);
        cmd_load(1, 0); wait_ready(1, 0);
        cmd_use(0, 0); cmd_use(1, 0);
        consume_qk(0, 0);
        cmd_rel(1, 0);
        delayed_stall_snapshot = global_stall_cycles;
        delayed_beats_snapshot = global_valid_beats;
        stall_mode = 2;
        cmd_load(1, 1);
        delayed_wait = 0;
        guard = 0;
        while (!((a_state == 2) && (a_tag == 1'b1))) begin
            if (a_rd_ok) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=STALE_K0_VISIBLE state=%0d tag=%0d", cyc, a_state, a_tag);
                $finish;
            end
            @(negedge clk);
            delayed_wait = delayed_wait + 1;
            guard = guard + 1;
            if (guard > 200) begin
                $display("LOADER_FAIL cycle=%0d module=phase2_loader event=DELAYED_K1_TIMEOUT state=%0d tag=%0d", cyc, a_state, a_tag);
                $finish;
            end
        end
        if (delayed_wait < 20) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=DELAYED_K1_NO_WAIT wait=%0d", cyc, delayed_wait);
            $finish;
        end
        if ((global_valid_beats - delayed_beats_snapshot) != 32) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=DELAYED_K1_BEATS got=%0d expected=32",
                     cyc, global_valid_beats - delayed_beats_snapshot);
            $finish;
        end
        stall_mode = 0;
        @(negedge clk);
        cmd_use(1, 1);
        consume_qk(0, 1);
        cmd_rel(1, 1);
        cmd_rel(0, 0);
        $display("LOADER_DELAYED_K1_OK wait=%0d stall_cycles=%0d beats=32",
                 delayed_wait, global_stall_cycles - delayed_stall_snapshot);

        // ---------------- Negative protocol tests ----------------
        // 1: load before start
        reset_dut;
        raw_load(0, 0);
        expect_err(2, 1);

        // 2: load on READY bank
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0);
        raw_load(0, 1);
        expect_err(3, 2);

        // 3: use before READY
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        raw_use(0, 0);
        expect_err(6, 3);

        // 4: use wrong tag on READY
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0);
        raw_use(0, 1);
        expect_err(7, 4);

        // 5: duplicate use while READING
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0); cmd_use(0, 0);
        raw_use(0, 0);
        expect_err(8, 5);

        // 6: release wrong tag while READING
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0); cmd_use(0, 0);
        raw_rel(0, 1);
        expect_err(10, 6);

        // 7: read Q while only READY
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0);
        q_rd_req = 1'b1; q_rd_row = 5'd0; q_rd_tag = 1'b0;
        #1;
        if (q_rd_ok || q_rd_data !== 128'd0) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=NEG7 not protected ok=%0d data=%032x", cyc, q_rd_ok, q_rd_data);
            $finish;
        end
        @(negedge clk);
        q_rd_req = 1'b0;
        expect_err(12, 7);

        // 8: read Q wrong tag while READING
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0); cmd_use(0, 0);
        q_rd_req = 1'b1; q_rd_row = 5'd0; q_rd_tag = 1'b1;
        #1;
        if (q_rd_ok || q_rd_data !== 128'd0) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=NEG8 not protected ok=%0d data=%032x", cyc, q_rd_ok, q_rd_data);
            $finish;
        end
        @(negedge clk);
        q_rd_req = 1'b0;
        expect_err(13, 8);

        // 9: load Q while Q READING
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0); wait_ready(0, 0); cmd_use(0, 0);
        raw_load(0, 1);
        expect_err(3, 9);

        // 10: out-of-range base aborts without invalid read
        reset_dut; start_dut(1900, K_BASE, V_BASE);
        raw_load(0, 1);
        #1;
        if (ext_en !== 8'h00) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=NEG10 invalid_en=%h while address out of range", cyc, ext_en);
            $finish;
        end
        @(negedge clk);
        @(negedge clk);
        expect_err(18, 10);
        if (loading !== 1'b0 || q_state !== 2'd0) begin
            $display("LOADER_FAIL cycle=%0d module=phase2_loader event=NEG10 not aborted loading=%0d q_state=%0d", cyc, loading, q_state);
            $finish;
        end

        // 11: start while busy
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        cmd_load(0, 0);
        start = 1'b1;
        @(negedge clk);
        start = 1'b0;
        expect_err(4, 11);

        // 12: release before READING
        reset_dut; start_dut(Q_BASE, K_BASE, V_BASE);
        raw_rel(1, 0);
        expect_err(9, 12);

        // Summary
        sum_fd = $fopen("build/loader_summary.txt", "w");
        $fdisplay(sum_fd, "prefetch_en=%0d", PREFETCH_EN);
        $fdisplay(sum_fd, "start_cycle=%0d", start_cycle);
        $fdisplay(sum_fd, "end_cycle=%0d", end_cycle);
        $fdisplay(sum_fd, "main_cycles=%0d", end_cycle - start_cycle + 1);
        $fdisplay(sum_fd, "main_valid_beats=%0d", main_beats);
        $fdisplay(sum_fd, "main_overlap_cycles=%0d", main_overlap);
        $fdisplay(sum_fd, "main_consumer_cycles=%0d", main_consumer_cycles);
        $fdisplay(sum_fd, "init_wait_cycles=%0d", init_wait_total);
        $fdisplay(sum_fd, "prefetch_wait_cycles=%0d", prefetch_wait_total);
        $fdisplay(sum_fd, "main_stall_cycles=%0d", main_stalls);
        $fdisplay(sum_fd, "main_load_cmds=%0d", main_load_idx);
        $fdisplay(sum_fd, "main_done_events=%0d", main_done_events);
        $fdisplay(sum_fd, "main_use_events=%0d", main_use_events);
        $fdisplay(sum_fd, "main_rel_events=%0d", main_rel_events);
        $fdisplay(sum_fd, "main_event_total=%0d", main_ev_idx);
        $fdisplay(sum_fd, "q_read_cycles=%0d", q_read_cycles);
        $fdisplay(sum_fd, "a_read_cycles=%0d", a_read_cycles);
        $fdisplay(sum_fd, "b_read_cycles=%0d", b_read_cycles);
        $fdisplay(sum_fd, "delayed_k1_wait_cycles=%0d", delayed_wait);
        $fdisplay(sum_fd, "delayed_k1_stall_cycles=%0d", global_stall_cycles - delayed_stall_snapshot);
        $fdisplay(sum_fd, "delayed_k1_valid_beats=%0d", global_valid_beats - delayed_beats_snapshot);
        $fdisplay(sum_fd, "negative_tests=%0d", negative_tests);
        $fdisplay(sum_fd, "errors=%0d", errors);
        $fclose(sum_fd);
        $fclose(tr_fd);
        $fclose(ev_fd);
        $display("LOADER_PASS prefetch=%0d main_beats=%0d overlap=%0d init_wait=%0d prefetch_wait=%0d delayed_wait=%0d neg=%0d",
                 PREFETCH_EN, main_beats, main_overlap, init_wait_total, prefetch_wait_total, delayed_wait, negative_tests);
        $finish;
    end
endmodule
