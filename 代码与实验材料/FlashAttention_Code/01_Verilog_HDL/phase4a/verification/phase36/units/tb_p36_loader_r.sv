`timescale 1ns/1ps
// Phase 3.6 directed unit test for the R loader address path and boundary rules.
// Reference addresses are computed from the direct formula (not from DUT state):
//   Q/K lane l beat t = base + 256*blk + 32*l + t
//   V   lane l beat t = base + 256*blk + l + 8*t
module tb_p36_loader_r;
    localparam integer ADDR_W = 11;
    localparam integer DEPTH = 2048;
    localparam [1:0] KIND_Q = 2'd0, KIND_A = 2'd1, KIND_B = 2'd2;
    localparam [1:0] ST_EMPTY = 2'd0, ST_READY = 2'd2, ST_READING = 2'd3;

    reg clk = 0;
    always #5 clk = ~clk;
    reg rst_n, start;
    reg [10:0] q_base_addr, k_base_addr, v_base_addr;
    wire [7:0] ext_en;
    wire [87:0] ext_addr;
    reg [127:0] ext_rdata;
    reg ext_stall;
    reg load_valid;
    wire load_ready;
    reg [1:0] load_kind;
    reg load_blk;
    wire load_done_valid;
    wire [1:0] load_done_kind;
    wire load_done_blk;
    reg use_valid, rel_valid;
    wire use_ready, rel_ready;
    reg [1:0] use_kind, rel_kind;
    reg use_blk, rel_blk;
    reg q_rd_req, a_rd_req, b_rd_req;
    reg [4:0] q_rd_row, a_rd_row, b_rd_row;
    reg q_rd_tag, a_rd_tag, b_rd_tag;
    wire [127:0] q_rd_data, a_rd_data, b_rd_data;
    wire q_rd_ok, a_rd_ok, b_rd_ok;
    wire [1:0] q_state, a_state, b_state;
    wire q_tag, a_tag, b_tag;
    wire loading;
    wire [1:0] load_kind_r;
    wire load_blk_r;
    wire [4:0] beat_r;
    wire [15:0] dbg_total_beats;
    wire [7:0] dbg_done_count;
    wire [15:0] dbg_stall_cycles;
    wire [15:0] dbg_use_count, dbg_rel_count;
    wire cfg_prefetch_en;
    wire err_valid;
    wire [4:0] err_code;
    wire [1:0] err_kind;
    wire err_tag;
    wire [4:0] err_row;
    wire [7:0] err_count;
    reg err_clear;

    phase2_loader dut (
        .clk(clk), .rst_n(rst_n), .start(start),
        .q_base_addr(q_base_addr), .k_base_addr(k_base_addr), .v_base_addr(v_base_addr),
        .ext_en(ext_en), .ext_addr(ext_addr), .ext_rdata(ext_rdata), .ext_stall(ext_stall),
        .load_valid(load_valid), .load_ready(load_ready), .load_kind(load_kind), .load_blk(load_blk),
        .load_done_valid(load_done_valid), .load_done_kind(load_done_kind), .load_done_blk(load_done_blk),
        .use_valid(use_valid), .use_ready(use_ready), .use_kind(use_kind), .use_blk(use_blk),
        .rel_valid(rel_valid), .rel_ready(rel_ready), .rel_kind(rel_kind), .rel_blk(rel_blk),
        .q_rd_req(q_rd_req), .q_rd_row(q_rd_row), .q_rd_tag(q_rd_tag), .q_rd_data(q_rd_data), .q_rd_ok(q_rd_ok),
        .a_rd_req(a_rd_req), .a_rd_row(a_rd_row), .a_rd_tag(a_rd_tag), .a_rd_data(a_rd_data), .a_rd_ok(a_rd_ok),
        .b_rd_req(b_rd_req), .b_rd_row(b_rd_row), .b_rd_tag(b_rd_tag), .b_rd_data(b_rd_data), .b_rd_ok(b_rd_ok),
        .q_state(q_state), .q_tag(q_tag), .a_state(a_state), .a_tag(a_tag), .b_state(b_state), .b_tag(b_tag),
        .loading(loading), .load_kind_r(load_kind_r), .load_blk_r(load_blk_r), .beat_r(beat_r),
        .dbg_total_beats(dbg_total_beats), .dbg_done_count(dbg_done_count),
        .dbg_stall_cycles(dbg_stall_cycles), .dbg_use_count(dbg_use_count), .dbg_rel_count(dbg_rel_count),
        .cfg_prefetch_en(cfg_prefetch_en),
        .err_valid(err_valid), .err_code(err_code), .err_kind(err_kind), .err_tag(err_tag),
        .err_row(err_row), .err_count(err_count), .err_clear(err_clear)
    );

    reg [15:0] mem [0:DEPTH-1];
    integer gi;
    always @* begin
        ext_rdata = 128'd0;
        for (gi = 0; gi < 8; gi = gi + 1)
            ext_rdata[gi*16 +: 16] = mem[ext_addr[gi*11 +: 11]];
    end

    reg [127:0] pre_q [0:31], pre_a [0:31], pre_b [0:31];

    integer total_errors;
    integer scenarios, legal_txns, error_txns, stall_txns, reload_txns, bypass_txns;
    integer legal_beats_total, error_first_count, error_mid_count, error_last_count;
    integer boundary_b0, boundary_b1, nonaligned_txns, maxbase_txns, next_legal_after_err;
    integer cov_stall_first, cov_stall_mid, cov_stall_last, cov_stall_err_priority;
    integer mem_epoch;
    string cur_tag;

    function automatic [10:0] exp_addr(input [1:0] kind, input [11:0] B,
                                       input integer lane, input integer beat);
        reg [11:0] a;
        begin
            if (kind == KIND_B)
                a = B + lane + beat * 8;
            else
                a = B + lane * 32 + beat;
            exp_addr = a[10:0];
        end
    endfunction

    function automatic [127:0] exp_beat_data(input [1:0] kind, input [11:0] B,
                                             input integer beat);
        integer l;
        reg [127:0] d;
        begin
            d = 128'd0;
            for (l = 0; l < 8; l = l + 1)
                d[l*16 +: 16] = mem[exp_addr(kind, B, l, beat)];
            exp_beat_data = d;
        end
    endfunction

    task automatic fail(input string msg);
        begin
            total_errors = total_errors + 1;
            $display("FAIL: %0s", msg);
        end
    endtask

    task automatic fill_mem(input integer epoch);
        integer i;
        reg [15:0] v;
        begin
            for (i = 0; i < DEPTH; i = i + 1) begin
                v = (i * 37 + 16'hA5C3) ^ (epoch * 16'h1357);
                mem[i] = v;
            end
        end
    endtask

    task automatic clear_inputs;
        begin
            start = 0; load_valid = 0; load_kind = 0; load_blk = 0;
            ext_stall = 0; use_valid = 0; use_kind = 0; use_blk = 0;
            rel_valid = 0; rel_kind = 0; rel_blk = 0;
            q_rd_req = 0; a_rd_req = 0; b_rd_req = 0;
            q_rd_row = 0; a_rd_row = 0; b_rd_row = 0;
            q_rd_tag = 0; a_rd_tag = 0; b_rd_tag = 0;
            err_clear = 0;
        end
    endtask

    task automatic do_reset;
        begin
            @(negedge clk);
            clear_inputs;
            rst_n = 0;
            repeat (3) @(negedge clk);
            rst_n = 1;
            @(negedge clk);
            if (loading !== 1'b0 || q_state !== ST_EMPTY || a_state !== ST_EMPTY ||
                b_state !== ST_EMPTY || err_valid !== 1'b0 || load_done_valid !== 1'b0)
                fail("reset/state not clean");
            if (ext_en !== 8'h00) fail("ext_en active after reset");
            if (dut.cache_we_q !== 1'b0 || dut.cache_we_a !== 1'b0 || dut.cache_we_b !== 1'b0)
                fail("cache write enable X/active after reset");
        end
    endtask

    task automatic pulse_start(input [10:0] qb, input [10:0] kb, input [10:0] vb);
        begin
            @(negedge clk);
            q_base_addr = qb; k_base_addr = kb; v_base_addr = vb;
            start = 1'b1;
            @(posedge clk);
            @(negedge clk);
            start = 1'b0;
            if (err_valid !== 1'b0) fail("unexpected error after start");
        end
    endtask

    task automatic do_clear_err;
        begin
            @(negedge clk);
            err_clear = 1'b1;
            @(posedge clk);
            @(negedge clk);
            err_clear = 1'b0;
            if (err_valid !== 1'b0 || err_code !== 5'd0 || err_count !== 8'd0)
                fail("err_clear did not clear sticky error");
        end
    endtask

    task automatic snapshot_cache;
        integer i;
        begin
            for (i = 0; i < 32; i = i + 1) begin
                pre_q[i] = dut.q_cache[i];
                pre_a[i] = dut.a_cache[i];
                pre_b[i] = dut.b_cache[i];
            end
        end
    endtask

    task automatic check_legal_cycle(input [1:0] kind, input [11:0] B, input integer beat);
        integer l;
        reg [10:0] want;
        reg we_bad;
        begin
            if (ext_en !== 8'hff)
                fail($sformatf("legal beat %0d ext_en=%02x expected ff", beat, ext_en));
            if (beat_r !== beat[4:0])
                fail($sformatf("legal beat_r=%0d expected %0d", beat_r, beat));
            if ((^ext_en) === 1'bx || (^ext_addr) === 1'bx || (^beat_r) === 1'bx ||
                !((dut.cache_we_q === 1'b0) || (dut.cache_we_q === 1'b1)) ||
                !((dut.cache_we_a === 1'b0) || (dut.cache_we_a === 1'b1)) ||
                !((dut.cache_we_b === 1'b0) || (dut.cache_we_b === 1'b1)) ||
                !((loading === 1'b0) || (loading === 1'b1)))
                fail($sformatf("X on legal beat %0d control/address", beat));
            for (l = 0; l < 8; l = l + 1) begin
                want = exp_addr(kind, B, l, beat);
                if (ext_addr[l*11 +: 11] !== want)
                    fail($sformatf("%0s: beat %0d lane %0d addr=%0d expected %0d", cur_tag, beat, l,
                                   ext_addr[l*11 +: 11], want));
            end
            we_bad = 0;
            if (kind == KIND_Q)
                we_bad = (dut.cache_we_q !== 1'b1) || (dut.cache_we_a !== 1'b0) || (dut.cache_we_b !== 1'b0);
            if (kind == KIND_A)
                we_bad = (dut.cache_we_a !== 1'b1) || (dut.cache_we_q !== 1'b0) || (dut.cache_we_b !== 1'b0);
            if (kind == KIND_B)
                we_bad = (dut.cache_we_b !== 1'b1) || (dut.cache_we_q !== 1'b0) || (dut.cache_we_a !== 1'b0);
            if (we_bad) fail($sformatf("beat %0d cache write-enable bank mismatch", beat));
            if (err_valid !== 1'b0) fail($sformatf("beat %0d unexpected err_valid", beat));
        end
    endtask

    task automatic check_bad_cycle(input [1:0] kind, input [11:0] B, input integer beat);
        begin
            if (ext_en !== 8'h00)
                fail($sformatf("illegal beat %0d ext_en=%02x expected 00", beat, ext_en));
            if (beat_r !== beat[4:0])
                fail($sformatf("illegal beat_r=%0d expected %0d", beat_r, beat));
            if (dut.addr_any_bad !== 1'b1)
                fail($sformatf("illegal beat %0d addr_any_bad=%b expected 1", beat, dut.addr_any_bad));
            if (dut.cache_we_q !== 1'b0 || dut.cache_we_a !== 1'b0 || dut.cache_we_b !== 1'b0)
                fail($sformatf("illegal beat %0d issued cache write", beat));
            if (err_valid !== 1'b0)
                fail($sformatf("illegal beat %0d err_valid asserted too early", beat));
        end
    endtask

    task automatic check_error_record(input [1:0] kind, input blk, input integer bad_beat,
                                      input [15:0] total_before, input [7:0] done_before);
        reg [1:0] tgt_state;
        begin
            tgt_state = (kind == KIND_Q) ? q_state : (kind == KIND_A) ? a_state : b_state;
            if (err_valid !== 1'b1) fail("expected err_valid on out-of-range abort");
            if (err_code !== 5'd18) fail($sformatf("err_code=%0d expected 18", err_code));
            if (err_kind !== kind) fail($sformatf("err_kind=%0d expected %0d", err_kind, kind));
            if (err_tag !== blk) fail($sformatf("err_tag=%0d expected %0d", err_tag, blk));
            if (err_row !== bad_beat[4:0]) fail($sformatf("err_row=%0d expected %0d", err_row, bad_beat));
            if (err_count !== 8'd1) fail($sformatf("err_count=%0d expected first error count 1", err_count));
            if (tgt_state !== ST_EMPTY) fail($sformatf("target bank state=%0d expected EMPTY after error", tgt_state));
            if (loading !== 1'b0) fail("loading remains set after error");
            if (load_done_valid !== 1'b0) fail("load_done_valid asserted on error abort");
            if (dbg_total_beats - total_before !== bad_beat[15:0])
                fail($sformatf("total_beats delta=%0d expected %0d", dbg_total_beats - total_before, bad_beat));
            if (dbg_done_count !== done_before) fail("done_count incremented on error abort");
        end
    endtask

    task automatic check_done_record(input [1:0] kind, input blk,
                                     input [15:0] total_before, input [7:0] done_before);
        reg [1:0] tgt_state;
        reg tgt_tag;
        begin
            tgt_state = (kind == KIND_Q) ? q_state : (kind == KIND_A) ? a_state : b_state;
            tgt_tag = (kind == KIND_Q) ? q_tag : (kind == KIND_A) ? a_tag : b_tag;
            if (load_done_valid !== 1'b1) fail("missing load_done_valid for legal load");
            if (load_done_kind !== kind || load_done_blk !== blk) fail("done kind/blk mismatch");
            if (tgt_state !== ST_READY || tgt_tag !== blk)
                fail($sformatf("bank state/tag=%0d/%0d expected READY/%0d", tgt_state, tgt_tag, blk));
            if (loading !== 1'b0) fail("loading still set after done");
            if (err_valid !== 1'b0) fail("unexpected error after legal load");
            if (dbg_total_beats - total_before !== 16'd32)
                fail($sformatf("legal total_beats delta=%0d expected 32", dbg_total_beats - total_before));
            if (dbg_done_count - done_before !== 8'd1)
                fail($sformatf("done_count delta=%0d expected 1", dbg_done_count - done_before));
        end
    endtask

    task automatic run_tx(input [1:0] kind, input blk, input [11:0] B,
                          input integer exp_bad_beat, input integer stall_beat, input integer stall_len,
                          input string tag);
        integer beat_i, i, row;
        reg done_seen, err_seen;
        reg [87:0] saved_addr;
        reg [15:0] total_before;
        reg [15:0] stalls_before;
        reg [7:0] done_before;
        reg [127:0] exp_pre_row, exp_new_row, got;
        integer bad_idx;
        begin
            scenarios = scenarios + 1;
            cur_tag = tag;
            snapshot_cache;
            total_before = dbg_total_beats;
            done_before = dbg_done_count;
            stalls_before = dbg_stall_cycles;
            bad_idx = (exp_bad_beat > 32) ? 32 : exp_bad_beat;

            @(negedge clk);
            load_kind = kind; load_blk = blk; load_valid = 1'b1;
            #1;
            if (load_ready !== 1'b1)
                fail($sformatf("%0s: load_ready=%b expected 1", tag, load_ready));
            @(posedge clk);
            @(negedge clk);
            load_valid = 1'b0;

            beat_i = 0; done_seen = 0; err_seen = 0;
            while (!done_seen && !err_seen) begin
                if (loading === 1'b0) begin
                    if (load_done_valid === 1'b1) begin
                        check_done_record(kind, blk, total_before, done_before);
                        if (bad_idx != 32) fail($sformatf("%0s: unexpected done for out-of-range", tag));
                        done_seen = 1'b1;
                    end else if (err_valid === 1'b1) begin
                        check_error_record(kind, blk, bad_idx, total_before, done_before);
                        err_seen = 1'b1;
                    end else begin
                        fail($sformatf("%0s: loading=0 with neither done nor error", tag));
                        err_seen = 1'b1;
                    end
                end else begin
                    if (beat_r !== beat_i[4:0])
                        fail($sformatf("%0s: beat_r=%0d expected %0d", tag, beat_r, beat_i));
                    if (stall_len > 0 && beat_i == stall_beat) begin
                        saved_addr = ext_addr;
                        ext_stall = 1'b1;
                        for (i = 0; i < stall_len; i = i + 1) begin
                            #1;
                            if (ext_en !== 8'h00) fail($sformatf("%0s: ext_en active during stall", tag));
                            if (beat_r !== beat_i[4:0]) fail($sformatf("%0s: beat changed during stall", tag));
                            if (ext_addr !== saved_addr) fail($sformatf("%0s: address changed during stall", tag));
                            if (err_valid !== 1'b0) fail($sformatf("%0s: error recorded before stall release", tag));
                            if (loading !== 1'b1) fail($sformatf("%0s: loading dropped during stall", tag));
                            @(posedge clk); @(negedge clk);
                        end
                        ext_stall = 1'b0;
                        #1;
                        stall_txns = stall_txns + 1;
                        if (stall_beat == 0) cov_stall_first = cov_stall_first + 1;
                        if (stall_beat > 0 && stall_beat < 31) cov_stall_mid = cov_stall_mid + 1;
                        if (stall_beat == 31) cov_stall_last = cov_stall_last + 1;
                        if (beat_i == bad_idx) cov_stall_err_priority = cov_stall_err_priority + 1;
                    end
                    if (beat_i < bad_idx) begin
                        check_legal_cycle(kind, B, beat_i);
                        @(posedge clk); @(negedge clk);
                        legal_beats_total = legal_beats_total + 1;
                        beat_i = beat_i + 1;
                    end else begin
                        check_bad_cycle(kind, B, beat_i);
                        @(posedge clk); @(negedge clk);
                    end
                end
            end
            if (stall_len > 0 && dbg_stall_cycles - stalls_before !== stall_len[15:0])
                fail($sformatf("%0s: stall_cycles delta=%0d expected %0d", tag,
                               dbg_stall_cycles - stalls_before, stall_len));

            for (row = 0; row < 32; row = row + 1) begin
                exp_new_row = exp_beat_data(kind, B, row);
                exp_pre_row = (kind == KIND_Q) ? pre_q[row] : (kind == KIND_A) ? pre_a[row] : pre_b[row];
                got = (kind == KIND_Q) ? dut.q_cache[row] : (kind == KIND_A) ? dut.a_cache[row] : dut.b_cache[row];
                if (row < bad_idx) begin
                    if (got !== exp_new_row)
                        fail($sformatf("%0s: cache row %0d wrong after legal beat", tag, row));
                end else begin
                    if (got !== exp_pre_row)
                        fail($sformatf("%0s: cache row %0d modified beyond illegal beat", tag, row));
                end
            end

            if (done_seen) begin
                legal_txns = legal_txns + 1;
            end else begin
                error_txns = error_txns + 1;
                if (bad_idx == 0) error_first_count = error_first_count + 1;
                else if (bad_idx == 31) error_last_count = error_last_count + 1;
                else error_mid_count = error_mid_count + 1;
            end
        end
    endtask

    task automatic read_release_check(input [1:0] kind, input blk, input [11:0] B, input string tag);
        integer row;
        reg [127:0] want, got;
        reg ok;
        begin
            @(negedge clk);
            use_valid = 1'b1; use_kind = kind; use_blk = blk;
            #1;
            if (use_ready !== 1'b1) fail($sformatf("%0s: use_ready=%b expected 1", tag, use_ready));
            @(posedge clk); @(negedge clk);
            use_valid = 1'b0;
            if (kind == KIND_Q && (q_state !== ST_READING)) fail($sformatf("%0s: Q not READING", tag));
            if (kind == KIND_A && (a_state !== ST_READING)) fail($sformatf("%0s: A not READING", tag));
            if (kind == KIND_B && (b_state !== ST_READING)) fail($sformatf("%0s: B not READING", tag));
            for (row = 0; row < 32; row = row + 1) begin
                @(negedge clk);
                if (kind == KIND_Q) begin q_rd_req = 1; q_rd_row = row; q_rd_tag = blk; end
                if (kind == KIND_A) begin a_rd_req = 1; a_rd_row = row; a_rd_tag = blk; end
                if (kind == KIND_B) begin b_rd_req = 1; b_rd_row = row; b_rd_tag = blk; end
                #1;
                want = exp_beat_data(kind, B, row);
                got = (kind == KIND_Q) ? q_rd_data : (kind == KIND_A) ? a_rd_data : b_rd_data;
                ok = (kind == KIND_Q) ? q_rd_ok : (kind == KIND_A) ? a_rd_ok : b_rd_ok;
                if (ok !== 1'b1 || got !== want)
                    fail($sformatf("%0s: cache read port row %0d ok=%b mismatch", tag, row, ok));
                q_rd_req = 0; a_rd_req = 0; b_rd_req = 0;
                @(posedge clk);
            end
            @(negedge clk);
            rel_valid = 1'b1; rel_kind = kind; rel_blk = blk;
            #1;
            if (rel_ready !== 1'b1) fail($sformatf("%0s: rel_ready=%b expected 1", tag, rel_ready));
            @(posedge clk); @(negedge clk);
            rel_valid = 1'b0;
            if (kind == KIND_Q && (q_state !== ST_EMPTY || q_tag !== 1'b0)) fail("Q release failed");
            if (kind == KIND_A && (a_state !== ST_EMPTY || a_tag !== 1'b0)) fail("A release failed");
            if (kind == KIND_B && (b_state !== ST_EMPTY || b_tag !== 1'b0)) fail("B release failed");
        end
    endtask

    task automatic legal_full(input [1:0] kind, input blk, input [11:0] B,
                              input integer stall_beat, input integer stall_len, input string tag);
        begin
            run_tx(kind, blk, B, 32, stall_beat, stall_len, tag);
            read_release_check(kind, blk, B, tag);
        end
    endtask

    task automatic illegal_tx(input [1:0] kind, input blk, input [11:0] B,
                              input integer bad_beat, input integer stall_beat, input integer stall_len,
                              input string tag);
        begin
            run_tx(kind, blk, B, bad_beat, stall_beat, stall_len, tag);
            do_clear_err;
        end
    endtask

    integer k, b;
    reg [11:0] B;
    reg [10:0] base;

    initial begin
        total_errors = 0; scenarios = 0; legal_txns = 0; error_txns = 0; stall_txns = 0;
        reload_txns = 0; bypass_txns = 0; legal_beats_total = 0; error_first_count = 0;
        error_mid_count = 0; error_last_count = 0; boundary_b0 = 0; boundary_b1 = 0;
        nonaligned_txns = 0; maxbase_txns = 0; next_legal_after_err = 0;
        cov_stall_first = 0; cov_stall_mid = 0; cov_stall_last = 0; cov_stall_err_priority = 0;
        mem_epoch = 0; fill_mem(mem_epoch);
        clear_inputs; rst_n = 0;
        do_reset;

        pulse_start(11'd0, 11'd512, 11'd1024);

        for (k = 0; k < 3; k = k + 1) begin
            for (b = 0; b < 2; b = b + 1) begin
                base = 1792 - 256 * b;
                if (k == 0) pulse_start(base, 11'd512, 11'd1024);
                if (k == 1) pulse_start(11'd0, base, 11'd1024);
                if (k == 2) pulse_start(11'd0, 11'd512, base);
                B = base + 256 * b;
                legal_full(k[1:0], b[0], B, -1, 0,
                    $sformatf("boundary_B1792_kind%0d_blk%0d", k, b));
                if (b == 0) boundary_b0 = boundary_b0 + 1; else boundary_b1 = boundary_b1 + 1;
            end
        end

        for (k = 0; k < 3; k = k + 1) begin
            for (b = 0; b < 2; b = b + 1) begin
                base = 1793 - 256 * b;
                if (k == 0) pulse_start(base, 11'd512, 11'd1024);
                if (k == 1) pulse_start(11'd0, base, 11'd1024);
                if (k == 2) pulse_start(11'd0, 11'd512, base);
                B = base + 256 * b;
                illegal_tx(k[1:0], b[0], B, 31, -1, 0,
                    $sformatf("B1793_last31_kind%0d_blk%0d", k, b));
                pulse_start(11'd64, 11'd256, 11'd128);
                if (k == 0) B = 12'd64;
                else if (k == 1) B = 12'd256;
                else B = 12'd128;
                legal_full(k[1:0], 1'b0, B,
                    -1, 0, $sformatf("post_error_legal_kind%0d", k));
                next_legal_after_err = next_legal_after_err + 1;
            end
        end

        for (k = 0; k < 3; k = k + 1) begin
            for (b = 0; b < 2; b = b + 1) begin
                if (k < 2) begin
                    base = 1824 - 256 * b;
                    if (k == 0) pulse_start(base, 11'd512, 11'd1024);
                    else pulse_start(11'd0, base, 11'd1024);
                    B = base + 256 * b;
                    illegal_tx(k[1:0], b[0], B, 0, -1, 0,
                        $sformatf("first_bad_QK_B1824_kind%0d_blk%0d", k, b));
                end else begin
                    base = 2041 - 256 * b;
                    pulse_start(11'd0, 11'd512, base);
                    B = base + 256 * b;
                    illegal_tx(2'd2, b[0], B, 0, -1, 0,
                        $sformatf("first_bad_V_B2041_blk%0d", b));
                end
            end
        end

        for (b = 0; b < 2; b = b + 1) begin
            base = 1800 - 256 * b;
            pulse_start(base, base, 11'd1024);
            B = base + 256 * b;
            illegal_tx(2'd0, b[0], B, 24, -1, 0, $sformatf("mid_bad_Q_B1800_blk%0d", b));
            pulse_start(11'd0, base, 11'd1024);
            illegal_tx(2'd1, b[0], B, 24, -1, 0, $sformatf("mid_bad_K_B1800_blk%0d", b));
            base = 1900 - 256 * b;
            pulse_start(11'd0, 11'd512, base);
            B = base + 256 * b;
            illegal_tx(2'd2, b[0], B, 18, -1, 0, $sformatf("mid_bad_V_B1900_blk%0d", b));
        end

        pulse_start(11'd13, 11'd271, 11'd17);
        legal_full(2'd0, 1'b1, 12'd269, -1, 0, "nonaligned_Q_blk1");
        pulse_start(11'd0, 11'd271, 11'd512);
        legal_full(2'd1, 1'b0, 12'd271, -1, 0, "nonaligned_K_blk0");
        pulse_start(11'd0, 11'd512, 11'd17);
        legal_full(2'd2, 1'b1, 12'd273, -1, 0, "nonaligned_V_blk1");
        nonaligned_txns = nonaligned_txns + 3;

        pulse_start(11'd2047, 11'd2047, 11'd2047);
        illegal_tx(2'd0, 1'b0, 12'd2047, 0, -1, 0, "maxbase_Q_2047");
        illegal_tx(2'd1, 1'b0, 12'd2047, 0, -1, 0, "maxbase_K_2047");
        illegal_tx(2'd2, 1'b0, 12'd2047, 0, -1, 0, "maxbase_V_2047");
        maxbase_txns = maxbase_txns + 3;

        pulse_start(11'd17, 11'd512, 11'd1024);
        legal_full(2'd0, 1'b1, 12'd273, -1, 0, "reload_Q_before");
        mem_epoch = 1; fill_mem(mem_epoch);
        legal_full(2'd0, 1'b1, 12'd273, -1, 0, "reload_Q_same_block_after_mem_change");
        reload_txns = reload_txns + 1;

        pulse_start(11'd0, 11'd512, 11'd17);
        legal_full(2'd2, 1'b0, 12'd17, -1, 0, "reload_V_before");
        mem_epoch = 2; fill_mem(mem_epoch);
        legal_full(2'd2, 1'b0, 12'd17, -1, 0, "reload_V_same_block_after_mem_change");
        reload_txns = reload_txns + 1;

        pulse_start(11'd64, 11'd512, 11'd1024);
        legal_full(2'd0, 1'b0, 12'd64, 0, 2, "stall_first_Q");
        legal_full(2'd0, 1'b0, 12'd64, 10, 3, "stall_mid_Q");
        legal_full(2'd0, 1'b0, 12'd64, 31, 2, "stall_last_Q");
        legal_full(2'd1, 1'b0, 12'd512, 0, 2, "stall_first_K");
        legal_full(2'd2, 1'b0, 12'd1024, 17, 3, "stall_mid_V");

        pulse_start(11'd1793, 11'd512, 11'd1024);
        illegal_tx(2'd0, 1'b0, 12'd1793, 31, 31, 2, "stall_plus_bad_last_Q");
        pulse_start(11'd0, 11'd512, 11'd1793);
        illegal_tx(2'd2, 1'b0, 12'd1793, 31, 31, 3, "stall_plus_bad_last_V");
        pulse_start(11'd1800, 11'd512, 11'd1024);
        illegal_tx(2'd0, 1'b0, 12'd1800, 24, 24, 2, "stall_plus_bad_mid_Q");
        pulse_start(11'd64, 11'd256, 11'd128);
        legal_full(2'd0, 1'b1, 12'd320, -1, 0, "post_error_recovery_after_stall");
        next_legal_after_err = next_legal_after_err + 1;

        // start + load_valid same-cycle bypass on started state and all-empty banks.
        @(negedge clk);
        q_base_addr = 11'd100; k_base_addr = 11'd512; v_base_addr = 11'd1024;
        start = 1'b1; load_valid = 1'b1; load_kind = 2'd0; load_blk = 1'b1;
        #1;
        if (load_ready !== 1'b1) fail("same-cycle start+load not ready");
        @(posedge clk); @(negedge clk);
        start = 1'b0; load_valid = 1'b0;
        if (err_valid !== 1'b0) fail("same-cycle start+load raised error");
        begin : same_cycle_finish
            integer beat_i; reg done_seen2;
            beat_i = 0; done_seen2 = 0;
            while (!done_seen2) begin
                if (loading === 1'b0) begin
                    if (load_done_valid === 1'b1) done_seen2 = 1'b1;
                    else begin
                        fail("same-cycle transaction ended without done");
                        done_seen2 = 1'b1;
                    end
                end else begin
                    if (beat_i < 32) begin
                        check_legal_cycle(2'd0, 12'd356, beat_i);
                        @(posedge clk); @(negedge clk);
                        beat_i = beat_i + 1;
                    end else begin
                        fail("same-cycle transaction beat overflow");
                        done_seen2 = 1'b1;
                    end
                end
            end
        end
        read_release_check(2'd0, 1'b1, 12'd356, "same_cycle_start_load_bypass_Q");
        bypass_txns = bypass_txns + 1;

        if (total_errors == 0) begin
            $display("PASS: tb_p36_loader_r scenarios=%0d legal_txns=%0d error_txns=%0d stall_txns=%0d reloads=%0d bypass=%0d legal_beats=%0d errors=%0d",
                     scenarios, legal_txns, error_txns, stall_txns, reload_txns, bypass_txns,
                     legal_beats_total, total_errors);
            $display("COVERAGE boundary_b0=%0d boundary_b1=%0d error_first=%0d error_mid=%0d error_last=%0d nonaligned=%0d maxbase=%0d next_legal_after_err=%0d stall_first=%0d stall_mid=%0d stall_last=%0d stall_err_priority=%0d",
                     boundary_b0, boundary_b1, error_first_count, error_mid_count, error_last_count,
                     nonaligned_txns, maxbase_txns, next_legal_after_err, cov_stall_first,
                     cov_stall_mid, cov_stall_last, cov_stall_err_priority);
        end else begin
            $display("FAIL: tb_p36_loader_r errors=%0d", total_errors);
        end
        $finish;
    end
endmodule
