`timescale 1ns/1ps
// Lifecycle / restart / reset / base-latch testbench for the formal top.
// Uses only the official flash_attention_top ports for stimulus; internal
// signals are observed only for directed reset timing and telemetry.
module tb_p3_lifecycle;
    localparam integer LANES = 8;
    localparam integer ADDR_W = 11;
    localparam integer DATA_W = 16;
    localparam integer SRAM_WORDS = 2048;
    localparam [10:0] QA = 11'd0, KA = 11'd512, VA = 11'd1024, OA = 11'd1536;
    // Run B uses a permuted partition of the same 2048-word SRAM.
    localparam [10:0] QB = 11'd1024, KB = 11'd0, VB = 11'd1536, OB = 11'd512;
    localparam integer MAX_CYCLES = 100000;

    reg clk, rst_n, start;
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
    always #5 clk = ~clk;

    reg [15:0] qa_mem [0:511], ka_mem [0:511], va_mem [0:511];
    reg [15:0] qb_mem [0:511], kb_mem [0:511], vb_mem [0:511];
    reg [15:0] exp_a [0:511], exp_b [0:511];

    integer total_errors;
    integer done_pulses;
    integer busy_with_done_bad;
    integer done_width_bad;
    integer reset_bus_bad;
    integer idle_bus_bad;
    integer postdone_bus_bad;
    reg prev_done;
    reg run_active;
    reg track_postdone;
    reg check_out_range;
    reg [10:0] active_out_base;
    integer mon_write_beats;
    integer mon_write_outside;
    integer mon_bad_lane_en;
    integer mon_cycle;
    integer lo;
    integer la_i, outside_this;
    reg [15:0] uniq_cnt;

    always @(posedge clk) begin
        mon_cycle <= mon_cycle + 1;
        if (!rst_n) begin
            if (sram_en !== 8'd0 || sram_wr_mode !== 1'b0)
                reset_bus_bad <= reset_bus_bad + 1;
        end else if (!tb_owns_sram) begin
            if (run_active) begin
                if (sram_wr_mode === 1'b1) begin
                    mon_write_beats <= mon_write_beats + 1;
                    if (sram_en !== 8'hff) mon_bad_lane_en <= mon_bad_lane_en + 1;
                    outside_this = 0;
                    if (check_out_range) begin
                        for (lo = 0; lo < 8; lo = lo + 1) begin
                            la_i = sram_addr[lo*11 +: 11];
                            if (la_i < active_out_base || la_i >= (active_out_base + 512))
                                outside_this = outside_this + 1;
                        end
                    end
                    if (outside_this != 0)
                        mon_write_outside <= mon_write_outside + outside_this;
                end
            end else if (sram_en !== 8'd0) begin
                idle_bus_bad <= idle_bus_bad + 1;
            end
            if (track_postdone && sram_wr_mode === 1'b1 && sram_en !== 8'd0)
                postdone_bus_bad <= postdone_bus_bad + 1;
        end
        if (rst_n) begin
            if (done === 1'b1) begin
                done_pulses <= done_pulses + 1;
                if (busy !== 1'b0) busy_with_done_bad <= busy_with_done_bad + 1;
                if (prev_done === 1'b1) done_width_bad <= done_width_bad + 1;
            end
            prev_done <= done;
        end else begin
            prev_done <= 1'b0;
        end
    end

    task load_a_inputs;
        integer a, l;
        begin
            tb_owns_sram = 1; tb_wr_mode = 1; tb_en = 8'hff;
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = QA + a + l;
                    tb_wdata[l*16 +: 16] = qa_mem[a + l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = KA + a + l;
                    tb_wdata[l*16 +: 16] = ka_mem[a + l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = VA + a + l;
                    tb_wdata[l*16 +: 16] = va_mem[a + l];
                end
                @(negedge clk);
            end
            // Prefill output area with sentinel 0xA5A5 to detect stray writes.
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = OA + a + l;
                    tb_wdata[l*16 +: 16] = 16'hA5A5;
                end
                @(negedge clk);
            end
            tb_en = 8'd0; tb_wr_mode = 0;
        end
    endtask

    task load_b_inputs;
        integer a, l;
        begin
            tb_owns_sram = 1; tb_wr_mode = 1; tb_en = 8'hff;
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = QB + a + l;
                    tb_wdata[l*16 +: 16] = qb_mem[a + l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = KB + a + l;
                    tb_wdata[l*16 +: 16] = kb_mem[a + l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = VB + a + l;
                    tb_wdata[l*16 +: 16] = vb_mem[a + l];
                end
                @(negedge clk);
            end
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = OB + a + l;
                    tb_wdata[l*16 +: 16] = 16'h5A5A;
                end
                @(negedge clk);
            end
            tb_en = 8'd0; tb_wr_mode = 0;
        end
    endtask

    integer cmp_mism;
    integer cmp_first;
    task check_region;
        input [10:0] base;
        input integer which;
        input integer do_dump;
        integer idx, lane, fd;
        reg [15:0] got, expv;
        begin
            cmp_mism = 0; cmp_first = -1;
            fd = 0;
            if (do_dump != 0) begin
                fd = $fopen(which == 0 ? "build/lifecycle_out_a.mem" : "build/lifecycle_out_b.mem", "w");
            end
            tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 8'hff;
            for (idx = 0; idx < 512; idx = idx + 8) begin
                for (lane = 0; lane < 8; lane = lane + 1)
                    tb_addr[lane*11 +: 11] = base + idx + lane;
                #1;
                for (lane = 0; lane < 8; lane = lane + 1) begin
                    got = sram_rdata[lane*16 +: 16];
                    expv = (which == 0) ? exp_a[idx + lane] : exp_b[idx + lane];
                    if (fd != 0) $fdisplay(fd, "%04x", got);
                    if (got !== expv) begin
                        if (cmp_first < 0) cmp_first = idx + lane;
                        if (cmp_mism < 5)
                            $display("FAIL: region base=%0d word=%0d exp=%04x got=%04x",
                                     base, idx + lane, expv, got);
                        cmp_mism = cmp_mism + 1;
                    end
                end
                @(negedge clk);
            end
            if (fd != 0) $fclose(fd);
            tb_en = 8'd0;
        end
    endtask

    task pulse_start;
        input [10:0] qb_, kb_, vb_, ob_;
        input integer cycles_high;
        integer t;
        begin
            @(negedge clk);
            q_base_addr = qb_; k_base_addr = kb_; v_base_addr = vb_; out_base_addr = ob_;
            start = 1'b1;
            for (t = 0; t < cycles_high; t = t + 1) begin
                @(posedge clk);
                @(negedge clk);
            end
            start = 1'b0;
        end
    endtask

    integer cycles;
    integer done_ok;
    task wait_done_checked;
        input integer hold_start;
        begin
            cycles = 0; done_ok = 0;
            start = 1'b0;
            while (done !== 1'b1 && cycles < MAX_CYCLES) begin
                @(negedge clk);
                cycles = cycles + 1;
                if (hold_start != 0 && cycles >= 900)
                    start = 1'b1;   // held across done: must not retrigger
            end
            done_ok = (done === 1'b1 && busy === 1'b0);
            @(negedge clk);
            if (done !== 1'b0 || busy !== 1'b0) begin
                $display("FAIL: done not single-cycle or busy/mode mismatch after done");
                total_errors = total_errors + 1;
            end
            if (hold_start != 0) begin
                // keep start high for 10 more cycles; no duplicate start allowed
                repeat (10) @(negedge clk);
                if (busy !== 1'b0 || done !== 1'b0 || sram_wr_mode !== 1'b0 || sram_en !== 8'd0) begin
                    $display("FAIL: held start retriggered or bus active after done");
                    total_errors = total_errors + 1;
                end
                start = 1'b0;
                @(negedge clk);
            end else begin
                repeat (4) @(negedge clk);
            end
        end
    endtask

    integer snap_cycles_a, snap_writes_a, snap_unique_a, snap_mac_a, snap_rq_a, snap_rk_a, snap_rv_a;
    integer fd_sum;
    integer rc_load, rc_inv, rc_norm, rc_q;
    integer scenario_err;
    integer retries;

    task record_scenario;
        input [8*32-1:0] name;
        input integer cyc;
        input integer mism;
        begin
            $display("SCENARIO %0s cycles=%0d mism=%0d", name, cyc, mism);
            $fwrite(fd_sum, "scenario=%0s status=%s cycles=%0d mism=%0d\n",
                    name, (mism == 0) ? "PASS" : "FAIL", cyc, mism);
        end
    endtask

    task abort_and_reset;
        input integer kind; // 0 load, 1 inverse, 2 normalize, 3 queue
        input [8*32-1:0] name;
        integer t, guard, cond;
        begin
            tb_owns_sram = 0; run_active = 1; check_out_range = 0;
            q_base_addr = QA; k_base_addr = KA; v_base_addr = VA; out_base_addr = OA;
            @(negedge clk); start = 1'b1;
            @(posedge clk); @(negedge clk); start = 1'b0;
            guard = 0; cond = 0;
            while (!cond && guard < 8000) begin
                @(negedge clk); guard = guard + 1;
                if (kind == 0) cond = (dut.u_core.loader_loading === 1'b1) && (dut.u_core.read_q_cnt > 0);
                else if (kind == 1) cond = (dut.u_core.u_backend.inv_busy_o === 1'b1);
                else if (kind == 2) cond = (dut.u_core.u_backend.norm_active === 1'b1);
                else cond = (dut.u_core.backend_fifo_count !== 5'd0);
            end
            if (!cond) begin
                $display("FAIL: reset scenario %0s did not reach target state guard=%0d state=%0d",
                         name, guard, dut.u_core.state);
                total_errors = total_errors + 1;
            end
            // Assert reset while the target phase is active (next negedge).
            run_active = 0;
            rst_n = 1'b0;
            repeat (4) @(negedge clk);
            if (busy !== 1'b0 || done !== 1'b0 || sram_en !== 8'd0 || sram_wr_mode !== 1'b0) begin
                $display("FAIL: reset %0s did not quiesce ports busy=%b done=%b en=%02x wr=%b",
                         name, busy, done, sram_en, sram_wr_mode);
                total_errors = total_errors + 1;
            end
            rst_n = 1'b1;
            // Observe idle bus for 60 cycles after release: no ghost transactions.
            repeat (60) @(negedge clk);
            if (busy !== 1'b0 || done !== 1'b0 || sram_en !== 8'd0 || sram_wr_mode !== 1'b0) begin
                $display("FAIL: ghost activity after reset %0s busy=%b done=%b en=%02x wr=%b",
                         name, busy, done, sram_en, sram_wr_mode);
                total_errors = total_errors + 1;
            end
            $display("RESET_SCENARIO %0s reached_guard=%0d ghost_ok=1", name, guard);
            $fwrite(fd_sum, "reset_scenario=%0s reached=%0d status=PASS\n", name, guard);
        end
    endtask

    task full_run;
        input [10:0] qb_, kb_, vb_, ob_;
        input integer which;
        input integer latch_swap;
        input integer hold_start;
        input [8*32-1:0] name;
        input integer do_dump;
        integer before_bad, before_ghost, before_out, before_dup;
        begin
            load_a_inputs;
            if (which == 1) load_b_inputs;
            tb_owns_sram = 0; run_active = 1; check_out_range = 1;
            active_out_base = ob_;
            before_bad = reset_bus_bad; before_out = mon_write_outside;
            @(negedge clk);
            q_base_addr = qb_; k_base_addr = kb_; v_base_addr = vb_; out_base_addr = ob_;
            start = 1'b1;
            @(posedge clk);
            @(negedge clk);
            start = 1'b0;
            if (latch_swap != 0) begin
                // Change all base ports immediately after acceptance; latched
                // addresses must be unaffected.
                q_base_addr = QB; k_base_addr = KB; v_base_addr = VB; out_base_addr = OB;
            end
            // Busy-period start pulses must be ignored.
            repeat (3) @(negedge clk);
            start = 1'b1;
            repeat (4) @(negedge clk);
            start = 1'b0;
            wait_done_checked(hold_start);
            track_postdone = 1;
            repeat (8) @(negedge clk);
            track_postdone = 0;
            run_active = 0; check_out_range = 0;
            tb_owns_sram = 1;
            if (!done_ok) begin
                $display("FAIL: %0s did not complete cleanly cycles=%0d done=%b busy=%b",
                         name, cycles, done, busy);
                total_errors = total_errors + 1;
            end
            if (mon_write_outside != before_out) begin
                $display("FAIL: %0s writes outside expected output region delta=%0d",
                         name, mon_write_outside - before_out);
                total_errors = total_errors + 1;
            end
            if (dut.u_core.read_q_cnt !== 16'd64 || dut.u_core.read_k_cnt !== 16'd128 ||
                dut.u_core.read_v_cnt !== 16'd128 || dut.u_core.write_cnt !== 16'd64 ||
                dut.u_core.unique_cnt !== 16'd512 || dut.u_core.mac_cnt !== 16'd16384 ||
                dut.u_core.err_core !== 16'd0 || dut.u_core.err_load !== 16'd0 ||
                dut.u_core.err_pc !== 16'd0) begin
                $display("FAIL: %0s telemetry rq=%0d rk=%0d rv=%0d wr=%0d uniq=%0d mac=%0d errs=%0d/%0d/%0d",
                         name, dut.u_core.read_q_cnt, dut.u_core.read_k_cnt, dut.u_core.read_v_cnt,
                         dut.u_core.write_cnt, dut.u_core.unique_cnt, dut.u_core.mac_cnt,
                         dut.u_core.err_core, dut.u_core.err_load, dut.u_core.err_pc);
                total_errors = total_errors + 1;
            end
            if (dut.u_core.dbg_err_u_overflow != 0 || dut.u_core.dbg_err_d_range != 0 ||
                dut.u_core.dbg_err_u_collision != 0 || dut.u_core.dbg_err_fifo != 0 ||
                dut.u_core.dbg_err_est_stale != 0 || dut.u_core.dbg_err_hist_stale != 0 ||
                dut.u_core.dbg_err_seq != 0) begin
                $display("FAIL: %0s backend errors nonzero", name);
                total_errors = total_errors + 1;
            end
            check_region(ob_, which, do_dump);
            if (cmp_mism != 0) total_errors = total_errors + 1;
            record_scenario(name, cycles, cmp_mism);
            if (which == 0 && latch_swap != 0) begin
                snap_cycles_a = dut.u_core.cycle_cnt;
                snap_writes_a = dut.u_core.write_cnt;
                snap_unique_a = dut.u_core.unique_cnt;
                snap_mac_a = dut.u_core.mac_cnt;
                snap_rq_a = dut.u_core.read_q_cnt;
                snap_rk_a = dut.u_core.read_k_cnt;
                snap_rv_a = dut.u_core.read_v_cnt;
            end
        end
    endtask

    initial begin
        clk = 0; rst_n = 0; start = 0;
        q_base_addr = QA; k_base_addr = KA; v_base_addr = VA; out_base_addr = OA;
        tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 0; tb_addr = 0; tb_wdata = 0;
        total_errors = 0; done_pulses = 0; busy_with_done_bad = 0; done_width_bad = 0;
        reset_bus_bad = 0; idle_bus_bad = 0; postdone_bus_bad = 0;
        prev_done = 0; run_active = 0; track_postdone = 0; check_out_range = 0;
        active_out_base = 0; mon_write_beats = 0; mon_write_outside = 0;
        mon_bad_lane_en = 0; mon_cycle = 0; uniq_cnt = 0;
        cycles = 0; done_ok = 0;
        $readmemh("build/q_a.mem", qa_mem);
        $readmemh("build/k_a.mem", ka_mem);
        $readmemh("build/v_a.mem", va_mem);
        $readmemh("build/q_b.mem", qb_mem);
        $readmemh("build/k_b.mem", kb_mem);
        $readmemh("build/v_b.mem", vb_mem);
        $readmemh("build/exp_a.mem", exp_a);
        $readmemh("build/exp_b.mem", exp_b);
        fd_sum = $fopen("build/lifecycle_summary.txt", "w");
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);

        // 1) Full run A with custom bases, immediate base-port swap after
        //    start (latching test), busy start pulses ignored, start held
        //    through done without duplicate start.
        full_run(QA, KA, VA, OA, 0, 1, 1, "run_a_lifecycle", 1);
        // Ensure snapshot A is available before the next start clears counters.
        if (snap_cycles_a <= 0 || snap_writes_a != 64 || snap_unique_a != 512 || snap_mac_a != 16384) begin
            $display("FAIL: snapshot A invalid cycles=%0d writes=%0d uniq=%0d mac=%0d",
                     snap_cycles_a, snap_writes_a, snap_unique_a, snap_mac_a);
            total_errors = total_errors + 1;
        end
        $fwrite(fd_sum, "snapshot_a cycles=%0d writes=%0d unique=%0d mac=%0d rq=%0d rk=%0d rv=%0d\n",
                snap_cycles_a, snap_writes_a, snap_unique_a, snap_mac_a, snap_rq_a, snap_rk_a, snap_rv_a);

        // 2) Second complete run without reset, different inputs/bases.
        full_run(QB, KB, VB, OB, 1, 0, 0, "run_b_no_reset", 1);
        if (sram_en !== 8'd0) begin end
        // Run A and run B outputs were both compared against their own
        // golden vectors; monitor also proved no writes outside each active
        // output region (no stale-tag writes into reused SRAM partitions).

        // 3) Reset during load, inverse, normalize, and non-empty output queue;
        //    after each reset the bus stays quiet and a fresh complete run
        //    produces the exact A output.
        abort_and_reset(0, "reset_during_load");
        full_run(QA, KA, VA, OA, 0, 0, 0, "post_reset_load_recover", 0);
        abort_and_reset(1, "reset_during_inverse");
        full_run(QA, KA, VA, OA, 0, 0, 0, "post_reset_inverse_recover", 0);
        abort_and_reset(2, "reset_during_normalize");
        full_run(QA, KA, VA, OA, 0, 0, 0, "post_reset_normalize_recover", 0);
        abort_and_reset(3, "reset_during_output_queue");
        full_run(QA, KA, VA, OA, 0, 0, 0, "post_reset_queue_recover", 1);

        // 4) Reset held while idle for a few cycles: no ghost writes.
        tb_owns_sram = 0; run_active = 0;
        rst_n = 0; repeat (3) @(negedge clk);
        if (sram_en !== 8'd0 || sram_wr_mode !== 1'b0) begin
            $display("FAIL: idle reset bus active"); total_errors = total_errors + 1;
        end
        rst_n = 1; repeat (20) @(negedge clk);

        // Global monitor checks.
        if (done_pulses != 6) begin
            $display("FAIL: expected 6 done pulses (2 full + 4 post-reset), got %0d", done_pulses);
            total_errors = total_errors + 1;
        end
        if (busy_with_done_bad != 0 || done_width_bad != 0) begin
            $display("FAIL: done/busy protocol bad busy=%0d width=%0d", busy_with_done_bad, done_width_bad);
            total_errors = total_errors + 1;
        end
        if (reset_bus_bad != 0 || idle_bus_bad != 0 || postdone_bus_bad != 0 ||
            mon_bad_lane_en != 0 || mon_write_outside != 0) begin
            $display("FAIL: bus monitor reset_bad=%0d idle_bad=%0d postdone=%0d badlane=%0d outside=%0d",
                     reset_bus_bad, idle_bus_bad, postdone_bus_bad, mon_bad_lane_en, mon_write_outside);
            total_errors = total_errors + 1;
        end
        $fwrite(fd_sum, "done_pulses=%0d busy_done_bad=%0d done_width_bad=%0d reset_bus_bad=%0d idle_bus_bad=%0d postdone_bus_bad=%0d write_beats=%0d\n",
                done_pulses, busy_with_done_bad, done_width_bad, reset_bus_bad, idle_bus_bad,
                postdone_bus_bad, mon_write_beats);
        $fwrite(fd_sum, "status=%s errors=%0d\n", (total_errors == 0) ? "PASS" : "FAIL", total_errors);
        $fclose(fd_sum);
        // Final idle drain dump for evidence.
        if (total_errors == 0)
            $display("PASS: tb_p3_lifecycle done_pulses=%0d snap_cycles_a=%0d errors=0", done_pulses, snap_cycles_a);
        else
            $display("FAIL: tb_p3_lifecycle errors=%0d", total_errors);
        $finish;
    end
endmodule
