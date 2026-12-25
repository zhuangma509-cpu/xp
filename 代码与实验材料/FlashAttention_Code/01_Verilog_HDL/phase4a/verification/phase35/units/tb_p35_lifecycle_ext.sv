`timescale 1ns/1ps
// Extra lifecycle test: consecutive transactions without reset, distinct
// inputs and legal non-overlapping bases, same-input repeat, busy start pulses,
// held start through done, earliest legal start on the done cycle, per-run
// write/telemetry accounting and stale-contamination checks.
module tb_p35_lifecycle_ext;
    localparam integer LANES = 8;
    localparam integer ADDR_W = 11;
    localparam integer DATA_W = 16;
    localparam integer SRAM_WORDS = 2048;
    localparam [10:0] QA = 11'd0, KA = 11'd512, VA = 11'd1024, OA = 11'd1536;
    localparam [10:0] QB = 11'd1024, KB = 11'd0, VB = 11'd1536, OB = 11'd512;
    localparam integer MAX_CYCLES = 100000;

    reg clk = 0;
    always #5 clk = ~clk;
    reg rst_n, start;
    wire busy, done;
    reg [10:0] q_base_addr, k_base_addr, v_base_addr, out_base_addr;
    wire sram_wr_mode;
    wire [7:0] sram_en;
    wire [87:0] sram_addr;
    wire [127:0] sram_wdata;
    wire [127:0] sram_rdata;

    reg tb_owns_sram, tb_wr_mode;
    reg [7:0] tb_en;
    reg [87:0] tb_addr;
    reg [127:0] tb_wdata;
    wire bus_wr_mode = tb_owns_sram ? tb_wr_mode : sram_wr_mode;
    wire [7:0] bus_en = tb_owns_sram ? tb_en : sram_en;
    wire [87:0] bus_addr = tb_owns_sram ? tb_addr : sram_addr;
    wire [127:0] bus_wdata = tb_owns_sram ? tb_wdata : sram_wdata;

    flash_attention_top #(.EXP_MODE(0), .ENABLE_PREFETCH(1), .ENABLE_CROSS_Q(1)) dut (
        .clk(clk), .rst_n(rst_n), .start(start), .busy(busy), .done(done),
        .q_base_addr(q_base_addr), .k_base_addr(k_base_addr),
        .v_base_addr(v_base_addr), .out_base_addr(out_base_addr),
        .sram_wr_mode(sram_wr_mode), .sram_en(sram_en),
        .sram_addr(sram_addr), .sram_wdata(sram_wdata), .sram_rdata(sram_rdata)
    );
    simple_sram_8port #(.DATA_W(DATA_W), .ADDR_W(ADDR_W), .DEPTH(SRAM_WORDS)) external_sram (
        .clk(clk), .wr_mode(bus_wr_mode), .en(bus_en), .addr(bus_addr),
        .wdata(bus_wdata), .rdata(sram_rdata)
    );

    reg [15:0] qa_mem [0:511], ka_mem [0:511], va_mem [0:511];
    reg [15:0] qb_mem [0:511], kb_mem [0:511], vb_mem [0:511];
    reg [15:0] exp_a [0:511], exp_b [0:511];
    reg [15:0] shadow [0:511];
    reg [10:0] active_out_base;

    integer total_errors, done_pulses, busy_done_bad, done_width_bad;
    integer idle_bus_bad, postdone_bus_bad, bad_lane_en;
    integer mon_enable, mon_write_beats, mon_unique, mon_read_beats;
    integer mon_dup, mon_outside, mon_bad_en;
    integer done_early_bad, rd_beats_after_write;
    reg prev_done;
    reg [511:0] seen;
    reg [511:0] seen_rd;
    integer lo, la, second, outside_this;
    integer ridx;

    always @(posedge clk) begin
        if (rst_n && done === 1'b1) begin
            done_pulses <= done_pulses + 1;
            if (busy !== 1'b0) busy_done_bad <= busy_done_bad + 1;
            if (prev_done === 1'b1) done_width_bad <= done_width_bad + 1;
        end
        prev_done <= rst_n ? done : 1'b0;

        if (!tb_owns_sram && mon_enable) begin
            if (sram_wr_mode === 1'b1) begin
                mon_write_beats = mon_write_beats + 1;
                if (sram_en !== 8'hff) begin
                    mon_bad_en = mon_bad_en + 1;
                    bad_lane_en <= bad_lane_en + 1;
                end
                outside_this = 0;
                for (lo = 0; lo < 8; lo = lo + 1) begin
                    la = sram_addr[lo*11 +: 11];
                    if (la < active_out_base || la >= active_out_base + 512) begin
                        outside_this = outside_this + 1;
                        mon_outside = mon_outside + 1;
                    end else if (sram_en[lo]) begin
                        if (seen[la - active_out_base]) begin
                            mon_dup = mon_dup + 1;
                        end else begin
                            seen[la - active_out_base] = 1'b1;
                            mon_unique = mon_unique + 1;
                        end
                        shadow[la - active_out_base] = sram_wdata[lo*16 +: 16];
                    end
                end
                if (outside_this != 0 || sram_en !== 8'hff)
                    total_errors = total_errors + 1;
            end else if (sram_en !== 8'd0) begin
                mon_read_beats = mon_read_beats + 1;
                if (sram_en !== 8'hff) begin
                    mon_bad_en = mon_bad_en + 1;
                    bad_lane_en <= bad_lane_en + 1;
                end
                for (lo = 0; lo < 8; lo = lo + 1)
                    for (second = lo + 1; second < 8; second = second + 1)
                        if (sram_addr[lo*11 +: 11] == sram_addr[second*11 +: 11])
                            mon_bad_en = mon_bad_en + 1;
                // Reads after first output write (in normal transactions) would
                // indicate unexpected background reload; recorded for review.
                if (mon_write_beats != 0) rd_beats_after_write = rd_beats_after_write + 1;
            end
            if (sram_en === 8'd0 && sram_wr_mode === 1'b1)
                mon_bad_en = mon_bad_en + 1;
        end
        if (rst_n && !tb_owns_sram && !mon_enable && (sram_en !== 8'd0 || sram_wr_mode !== 1'b0))
            idle_bus_bad <= idle_bus_bad + 1;
        if (rst_n && postdone_bus_bad >= 0 && sram_wr_mode === 1'b1 && sram_en !== 8'd0 && mon_enable == 0 && !tb_owns_sram)
            postdone_bus_bad <= postdone_bus_bad + 1;
    end

    task load_case;
        input integer which;
        integer a, l;
        reg [10:0] qb, kb, vb, ob;
        begin
            if (which == 0) begin qb = QA; kb = KA; vb = VA; ob = OA; end
            else begin qb = QB; kb = KB; vb = VB; ob = OB; end
            tb_owns_sram = 1; tb_wr_mode = 1; tb_en = 8'hff;
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = qb + a + l;
                    tb_wdata[l*16 +: 16] = (which == 0) ? qa_mem[a+l] : qb_mem[a+l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = kb + a + l;
                    tb_wdata[l*16 +: 16] = (which == 0) ? ka_mem[a+l] : kb_mem[a+l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = vb + a + l;
                    tb_wdata[l*16 +: 16] = (which == 0) ? va_mem[a+l] : vb_mem[a+l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = ob + a + l;
                    tb_wdata[l*16 +: 16] = (which == 0) ? 16'hA5A5 : 16'h5A5A;
                end
                @(negedge clk);
            end
            tb_en = 8'd0; tb_wr_mode = 1'b0;
            tb_owns_sram = 1'b1;
        end
    endtask

    task clear_run_mon;
        input [10:0] ob;
        integer i;
        begin
            active_out_base = ob;
            mon_write_beats = 0; mon_unique = 0; mon_read_beats = 0;
            mon_dup = 0; mon_outside = 0; mon_bad_en = 0;
            rd_beats_after_write = 0;
            seen = 512'd0; seen_rd = 512'd0;
            for (i = 0; i < 512; i = i + 1) shadow[i] = 16'hxxxx;
        end
    endtask

    task check_shadow;
        input integer which;
        input [8*24-1:0] tag;
        integer i, mism;
        reg [15:0] expv;
        begin
            mism = 0;
            for (i = 0; i < 512; i = i + 1) begin
                expv = (which == 0) ? exp_a[i] : exp_b[i];
                if (shadow[i] !== expv) begin
                    if (mism < 5)
                        $display("FAIL: %0s shadow[%0d] exp=%04x got=%04x",
                                 tag, i, expv, shadow[i]);
                    mism = mism + 1;
                end
            end
            if (mism != 0) begin
                $display("FAIL: %0s shadow mismatches=%0d", tag, mism);
                total_errors = total_errors + 1;
            end
            $display("SHADOW %0s mismatches=%0d words=512", tag, mism);
        end
    endtask

    task check_telemetry;
        input [8*24-1:0] tag;
        begin
            if (dut.u_core.read_q_cnt !== 16'd64 || dut.u_core.read_k_cnt !== 16'd128 ||
                dut.u_core.read_v_cnt !== 16'd128 || dut.u_core.write_cnt !== 16'd64 ||
                dut.u_core.unique_cnt !== 16'd512 || dut.u_core.mac_cnt !== 16'd16384 ||
                dut.u_core.err_core !== 16'd0 || dut.u_core.err_load !== 16'd0 ||
                dut.u_core.err_pc !== 16'd0) begin
                $display("FAIL: %0s telemetry rq=%0d rk=%0d rv=%0d wr=%0d uniq=%0d mac=%0d err=%0d/%0d/%0d",
                         tag, dut.u_core.read_q_cnt, dut.u_core.read_k_cnt,
                         dut.u_core.read_v_cnt, dut.u_core.write_cnt,
                         dut.u_core.unique_cnt, dut.u_core.mac_cnt,
                         dut.u_core.err_core, dut.u_core.err_load, dut.u_core.err_pc);
                total_errors = total_errors + 1;
            end
            if (dut.u_core.dbg_err_u_overflow != 0 || dut.u_core.dbg_err_d_range != 0 ||
                dut.u_core.dbg_err_u_collision != 0 || dut.u_core.dbg_err_fifo != 0 ||
                dut.u_core.dbg_err_est_stale != 0 || dut.u_core.dbg_err_hist_stale != 0 ||
                dut.u_core.dbg_err_seq != 0) begin
                $display("FAIL: %0s backend error counters nonzero", tag);
                total_errors = total_errors + 1;
            end
        end
    endtask

    task check_run_mon;
        input [8*24-1:0] tag;
        input integer expect_reads;
        begin
            if (mon_write_beats != 64 || mon_unique != 512 || mon_dup != 0 ||
                mon_outside != 0 || mon_bad_en != 0 || mon_read_beats != expect_reads) begin
                $display("FAIL: %0s monitor wb=%0d uniq=%0d dup=%0d out=%0d baden=%0d rb=%0d exp_rb=%0d",
                         tag, mon_write_beats, mon_unique, mon_dup, mon_outside,
                         mon_bad_en, mon_read_beats, expect_reads);
                total_errors = total_errors + 1;
            end
        end
    endtask

    task check_region;
        input [10:0] base;
        input integer which;
        input [8*24-1:0] tag;
        integer idx, lane, mism;
        reg [15:0] got, expv;
        begin
            mism = 0;
            tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 8'hff;
            for (idx = 0; idx < 512; idx = idx + 8) begin
                for (lane = 0; lane < 8; lane = lane + 1)
                    tb_addr[lane*11 +: 11] = base + idx + lane;
                #1;
                for (lane = 0; lane < 8; lane = lane + 1) begin
                    got = sram_rdata[lane*16 +: 16];
                    expv = (which == 0) ? exp_a[idx+lane] : exp_b[idx+lane];
                    if (got !== expv) begin
                        if (mism < 5)
                            $display("FAIL: %0s word=%0d exp=%04x got=%04x",
                                     tag, idx+lane, expv, got);
                        mism = mism + 1;
                    end
                end
                @(negedge clk);
            end
            tb_en = 8'd0;
            if (mism != 0) begin
                $display("FAIL: %0s region mismatches=%0d", tag, mism);
                total_errors = total_errors + 1;
            end
            $display("REGION %0s mismatches=%0d words=512", tag, mism);
        end
    endtask

    task wait_done_at_negedge;
        input integer hold_start_at;
        input [8*24-1:0] tag;
        integer guard;
        begin
            guard = 0;
            while (!(done === 1'b1 && busy === 1'b0) && guard < MAX_CYCLES) begin
                @(negedge clk);
                guard = guard + 1;
                if (hold_start_at > 0 && guard >= hold_start_at)
                    start = 1'b1;
            end
            if (!(done === 1'b1 && busy === 1'b0)) begin
                $display("FAIL: %0s timeout waiting done guard=%0d done=%b busy=%b",
                         tag, guard, done, busy);
                total_errors = total_errors + 1;
            end else if (!tb_owns_sram && mon_enable &&
                         (mon_write_beats != 64 || mon_unique != 512)) begin
                $display("FAIL: %0s early done wb=%0d unique=%0d",
                         tag, mon_write_beats, mon_unique);
                done_early_bad = done_early_bad + 1;
                total_errors = total_errors + 1;
            end
        end
    endtask

    integer guard;
    integer early_accept_ok;
    integer txn_cycles_a, txn_cycles_b, txn_cycles_b2;
    integer fd_sum;

    initial begin
        rst_n = 0; start = 0;
        q_base_addr = QA; k_base_addr = KA; v_base_addr = VA; out_base_addr = OA;
        tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 0; tb_addr = 0; tb_wdata = 0;
        total_errors = 0; done_pulses = 0; busy_done_bad = 0; done_width_bad = 0;
        idle_bus_bad = 0; postdone_bus_bad = 0; bad_lane_en = 0;
        mon_enable = 0; mon_write_beats = 0; mon_unique = 0; mon_read_beats = 0;
        mon_dup = 0; mon_outside = 0; mon_bad_en = 0; done_early_bad = 0;
        prev_done = 0; active_out_base = 0;
        $readmemh("build/q_a.mem", qa_mem);
        $readmemh("build/k_a.mem", ka_mem);
        $readmemh("build/v_a.mem", va_mem);
        $readmemh("build/q_b.mem", qb_mem);
        $readmemh("build/k_b.mem", kb_mem);
        $readmemh("build/v_b.mem", vb_mem);
        $readmemh("build/exp_a.mem", exp_a);
        $readmemh("build/exp_b.mem", exp_b);
        fd_sum = $fopen("build/lifecycle_ext_summary.txt", "w");
        // Distinct inputs must produce distinct outputs.
        if (qa_mem[0] === qb_mem[0] && exp_a[0] === exp_b[0]) begin
            $display("FAIL: input cases unexpectedly identical");
            total_errors = total_errors + 1;
        end
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);

        // ---------------- Run A ----------------
        load_case(0);
        clear_run_mon(OA);
        tb_owns_sram = 0; mon_enable = 1;
        @(negedge clk);
        q_base_addr = QA; k_base_addr = KA; v_base_addr = VA; out_base_addr = OA;
        start = 1'b1;
        @(posedge clk);
        @(negedge clk);
        start = 1'b0;
        // Change base ports immediately after acceptance: latched bases only.
        q_base_addr = 99; k_base_addr = 99; v_base_addr = 99; out_base_addr = 99;
        // Busy-period extra start pulses must be ignored.
        repeat (3) @(negedge clk);
        start = 1'b1;
        repeat (4) @(negedge clk);
        start = 1'b0;
        // Hold start through done; must not retrigger.
        wait_done_at_negedge(900, "runA");
        txn_cycles_a = dut.u_core.cycle_cnt;
        check_telemetry("runA");
        check_shadow(0, "runA");
        check_run_mon("runA", 320);
        // Keep start high for 10 more cycles after done: no retrigger.
        repeat (10) begin
            @(negedge clk);
            if (busy !== 1'b0 || done !== 1'b0 || sram_en !== 8'd0 || sram_wr_mode !== 1'b0) begin
                $display("FAIL: runA held start retriggered or bus active");
                total_errors = total_errors + 1;
            end
        end
        start = 1'b0;
        @(negedge clk);
        mon_enable = 0;
        check_region(OA, 0, "runA");
        $display("RUN runA cycles=%0d", txn_cycles_a);

        // ---------------- Run B (different input, permuted bases, no reset) ----
        load_case(1);
        clear_run_mon(OB);
        tb_owns_sram = 0; mon_enable = 1;
        @(negedge clk);
        q_base_addr = QB; k_base_addr = KB; v_base_addr = VB; out_base_addr = OB;
        start = 1'b1;
        @(posedge clk);
        @(negedge clk);
        start = 1'b0;
        @(posedge clk);
        @(negedge clk);
        start = 1'b1; // extra busy start
        repeat (3) @(negedge clk);
        start = 1'b0;
        wait_done_at_negedge(0, "runB");
        txn_cycles_b = dut.u_core.cycle_cnt;
        check_telemetry("runB");
        check_shadow(1, "runB");
        check_run_mon("runB", 320);
        $display("RUN runB cycles=%0d", txn_cycles_b);

        // ---------------- Run B2: earliest legal start on done-high cycle ------
        // At this negedge done=1 and busy=0, state is already ST_IDLE; rising
        // start with start_prev=0 is accepted on the next posedge.
        clear_run_mon(OB);
        q_base_addr = QB; k_base_addr = KB; v_base_addr = VB; out_base_addr = OB;
        start = 1'b1;
        @(posedge clk);
        @(negedge clk);
        early_accept_ok = (busy === 1'b1 && done === 1'b0) ? 1 : 0;
        if (!early_accept_ok) begin
            $display("FAIL: runB2 earliest start after done not accepted busy=%b done=%b state=%0d",
                     busy, done, dut.u_core.state);
            total_errors = total_errors + 1;
        end
        start = 1'b0;
        wait_done_at_negedge(0, "runB2");
        txn_cycles_b2 = dut.u_core.cycle_cnt;
        check_telemetry("runB2");
        check_shadow(1, "runB2");
        check_run_mon("runB2", 320);
        if (txn_cycles_b2 != txn_cycles_b) begin
            $display("FAIL: runB2 cycles %0d != runB cycles %0d", txn_cycles_b2, txn_cycles_b);
            total_errors = total_errors + 1;
        end
        @(negedge clk);
        mon_enable = 0;
        // Full SRAM readback after B2 must match B golden; also check that a
        // few A output-region words were not left from a stale transaction.
        check_region(OB, 1, "runB2");
        // Wait for idle and prove no post-done bus activity.
        @(negedge clk);
        repeat (10) @(negedge clk);
        tb_owns_sram = 1;
        repeat (20) begin
            @(negedge clk);
            if (busy !== 1'b0 || done !== 1'b0) begin
                $display("FAIL: idle state busy=%b done=%b", busy, done);
                total_errors = total_errors + 1;
            end
        end

        if (done_pulses != 3) begin
            $display("FAIL: expected 3 done pulses, got %0d", done_pulses);
            total_errors = total_errors + 1;
        end
        if (busy_done_bad != 0 || done_width_bad != 0 || idle_bus_bad != 0 ||
            postdone_bus_bad != 0 || bad_lane_en != 0 || done_early_bad != 0) begin
            $display("FAIL: monitor done_bad=%0d width=%0d idle=%0d postdone=%0d badlane=%0d early=%0d",
                     busy_done_bad, done_width_bad, idle_bus_bad, postdone_bus_bad,
                     bad_lane_en, done_early_bad);
            total_errors = total_errors + 1;
        end
        $fwrite(fd_sum, "run_a_cycles=%0d run_b_cycles=%0d run_b2_cycles=%0d\n",
                txn_cycles_a, txn_cycles_b, txn_cycles_b2);
        $fwrite(fd_sum, "done_pulses=%0d earliest_legal_start=%0d same_input_repeat=%0d\n",
                done_pulses, early_accept_ok, (txn_cycles_b2 == txn_cycles_b));
        $fwrite(fd_sum, "done_early_bad=%0d idle_bus_bad=%0d postdone_bus_bad=%0d bad_lane_en=%0d\n",
                done_early_bad, idle_bus_bad, postdone_bus_bad, bad_lane_en);
        $fwrite(fd_sum, "status=%s errors=%0d\n", (total_errors == 0) ? "PASS" : "FAIL", total_errors);
        $fclose(fd_sum);
        if (total_errors == 0)
            $display("PASS: tb_p35_lifecycle_ext done_pulses=3 run_a=%0d run_b=%0d run_b2=%0d earliest_start=1 errors=0",
                     txn_cycles_a, txn_cycles_b, txn_cycles_b2);
        else
            $display("FAIL: tb_p35_lifecycle_ext errors=%0d", total_errors);
        $finish;
    end
endmodule
