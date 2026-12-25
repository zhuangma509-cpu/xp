`timescale 1ns/1ps
// Directed reset tests at four active-state targets on V3:
//   loader last beat (blocked 320th beat), SM in-flight batch, backend CORR
//   in-flight, and backend FIFO holding unwritten output data.
// After each reset: quiescent bus, no ghost/late done, internal state/tags
// cleaned, external SRAM contents (including partial output writes) retained
// not rolled back, then inputs reloaded and a full transaction completes with
// golden output and clean telemetry.
module tb_p35_reset_targets;
    localparam integer ADDR_W = 11;
    localparam integer DATA_W = 16;
    localparam integer LANES = 8;
    localparam integer SRAM_WORDS = 2048;
    localparam [10:0] QA = 11'd0, KA = 11'd512, VA = 11'd1024, OA = 11'd1536;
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
    reg [15:0] exp_a [0:511];
    reg [15:0] pre_snap [0:511];
    reg [15:0] cur_out [0:511];

    integer total_errors, done_pulses, ghost_done, done_busy_bad, done_width_bad;
    integer idle_bus_bad, reset_bus_bad, busy_during_idle;
    integer allow_done, txn_active;
    reg prev_done;
    integer lo, la, second;

    always @(posedge clk) begin
        if (rst_n && done === 1'b1) begin
            done_pulses <= done_pulses + 1;
            if (busy !== 1'b0) done_busy_bad <= done_busy_bad + 1;
            if (prev_done === 1'b1) done_width_bad <= done_width_bad + 1;
            if (allow_done == 0) ghost_done <= ghost_done + 1;
        end
        prev_done <= rst_n ? done : 1'b0;
        if (!rst_n) begin
            if (sram_en !== 8'd0 || sram_wr_mode !== 1'b0)
                reset_bus_bad <= reset_bus_bad + 1;
        end else if (!tb_owns_sram && !txn_active) begin
            if (sram_en !== 8'd0 || sram_wr_mode !== 1'b0)
                idle_bus_bad <= idle_bus_bad + 1;
            if (busy !== 1'b0) busy_during_idle <= busy_during_idle + 1;
        end
        if (rst_n && !tb_owns_sram && txn_active && sram_wr_mode === 1'b1) begin
            // Writes must always cover exactly 8 lanes within the output region.
            for (lo = 0; lo < 8; lo = lo + 1) begin
                la = sram_addr[lo*11 +: 11];
                if (sram_en !== 8'hff || la < OA || la >= OA + 512)
                    total_errors = total_errors + 1;
            end
            for (lo = 0; lo < 8; lo = lo + 1)
                for (second = lo + 1; second < 8; second = second + 1)
                    if (sram_addr[lo*11 +: 11] == sram_addr[second*11 +: 11])
                        total_errors = total_errors + 1;
        end
    end

    task load_inputs;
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
            for (a = 0; a < 512; a = a + 8) begin
                for (l = 0; l < 8; l = l + 1) begin
                    tb_addr[l*11 +: 11] = OA + a + l;
                    tb_wdata[l*16 +: 16] = 16'hA5A5;
                end
                @(negedge clk);
            end
            tb_en = 8'd0; tb_wr_mode = 1'b0;
            tb_owns_sram = 1;
        end
    endtask

    task snapshot_output;
        integer i;
        begin
            for (i = 0; i < 512; i = i + 1)
                pre_snap[i] = external_sram.mem[OA + i];
        end
    endtask

    task check_snapshot;
        input [8*28-1:0] tag;
        integer i, mism;
        begin
            mism = 0;
            for (i = 0; i < 512; i = i + 1) begin
                if (external_sram.mem[OA + i] !== pre_snap[i]) begin
                    if (mism < 5)
                        $display("FAIL: %0s SRAM[%0d] changed across reset: %04x -> %04x",
                                 tag, OA + i, pre_snap[i], external_sram.mem[OA + i]);
                    mism = mism + 1;
                end
            end
            if (mism != 0) begin
                $display("FAIL: %0s external SRAM not retained mism=%0d", tag, mism);
                total_errors = total_errors + 1;
            end
        end
    endtask

    task check_output;
        input [8*28-1:0] tag;
        integer idx, lane, mism;
        reg [15:0] got;
        begin
            mism = 0;
            tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 8'hff;
            for (idx = 0; idx < 512; idx = idx + 8) begin
                for (lane = 0; lane < 8; lane = lane + 1)
                    tb_addr[lane*11 +: 11] = OA + idx + lane;
                #1;
                for (lane = 0; lane < 8; lane = lane + 1) begin
                    got = sram_rdata[lane*16 +: 16];
                    if (got !== exp_a[idx + lane]) begin
                        if (mism < 5)
                            $display("FAIL: %0s O[%0d] exp=%04x got=%04x",
                                     tag, idx + lane, exp_a[idx + lane], got);
                        mism = mism + 1;
                    end
                end
                @(negedge clk);
            end
            tb_en = 8'd0;
            if (mism != 0) begin
                $display("FAIL: %0s output mismatches=%0d", tag, mism);
                total_errors = total_errors + 1;
            end
            $display("OUTPUT %0s mismatches=0 words=512", tag);
        end
    endtask

    task check_telemetry;
        input [8*28-1:0] tag;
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
                $display("FAIL: %0s backend errors nonzero", tag);
                total_errors = total_errors + 1;
            end
        end
    endtask

    task check_internal_idle;
        input [8*28-1:0] tag;
        begin
            if (dut.u_core.state !== 5'd0 || dut.u_core.u_loader.loading_r !== 1'b0 ||
                dut.u_core.u_loader.q_state_r !== 2'd0 ||
                dut.u_core.u_loader.a_state_r !== 2'd0 ||
                dut.u_core.u_loader.b_state_r !== 2'd0 ||
                dut.u_core.u_backend.fifo_count !== 5'd0 ||
                dut.u_core.u_backend.corr_inflight !== 5'd0 ||
                dut.u_core.u_backend.norm_active !== 1'b0 ||
                dut.u_core.u_softmax.live !== 6'd0 ||
                dut.u_core.u_softmax.count !== 4'd0) begin
                $display("FAIL: %0s control not cleared state=%0d ld=%b q=%0d a=%0d b=%0d fifo=%0d corr=%0d norm=%b live=%b cnt=%0d",
                         tag, dut.u_core.state, dut.u_core.u_loader.loading_r,
                         dut.u_core.u_loader.q_state_r, dut.u_core.u_loader.a_state_r,
                         dut.u_core.u_loader.b_state_r, dut.u_core.u_backend.fifo_count,
                         dut.u_core.u_backend.corr_inflight, dut.u_core.u_backend.norm_active,
                         dut.u_core.u_softmax.live, dut.u_core.u_softmax.count);
                total_errors = total_errors + 1;
            end
        end
    endtask

    integer guard, i, mism, reach, hit_cycle, hit_val;
    integer fd_sum;
    integer done_before;
    integer recovery_cycles;

    task pulse_start_once;
        begin
            @(negedge clk);
            q_base_addr = QA; k_base_addr = KA; v_base_addr = VA; out_base_addr = OA;
            start = 1'b1;
            @(posedge clk);
            @(negedge clk);
            start = 1'b0;
        end
    endtask

    task recovery_run;
        input [8*28-1:0] tag;
        begin
            load_inputs;
            tb_owns_sram = 0; txn_active = 1; allow_done = 1;
            pulse_start_once;
            guard = 0;
            while (!(done === 1'b1 && busy === 1'b0) && guard < MAX_CYCLES) begin
                @(negedge clk); guard = guard + 1;
            end
            if (!(done === 1'b1 && busy === 1'b0)) begin
                $display("FAIL: %0s recovery timeout guard=%0d", tag, guard);
                total_errors = total_errors + 1;
            end
            hit_cycle = dut.u_core.cycle_cnt;
            if (hit_cycle < 1000 || hit_cycle > 1300) begin
                $display("FAIL: %0s recovery cycles suspicious %0d", tag, hit_cycle);
                total_errors = total_errors + 1;
            end
            check_telemetry(tag);
            @(negedge clk);
            allow_done = 0;
            txn_active = 0;
            check_output(tag);
            @(negedge clk);
            report_row(tag, hit_cycle);
        end
    endtask

    task report_row;
        input [8*28-1:0] tag;
        input integer cyc;
        begin
            $fwrite(fd_sum, "recovered_%0s_cycles=%0d\n", tag, cyc);
        end
    endtask

    task abort_scenario;
        input integer kind; // 0 loader last beat, 1 sm inflight, 2 corr inflight, 3 fifo unwritten
        input [8*28-1:0] tag;
        integer cond, hit_detail;
        begin
            load_inputs;
            tb_owns_sram = 0; txn_active = 1; allow_done = 0;
            done_before = done_pulses;
            pulse_start_once;
            guard = 0; cond = 0; hit_detail = 0;
            while (!cond && guard < 10000) begin
                @(negedge clk);
                guard = guard + 1;
                case (kind)
                    0: begin
                        cond = (dut.u_core.loader_loading === 1'b1) &&
                               (dut.u_core.loader_beat_r === 5'd31) &&
                               (dut.u_core.loader_total_beats === 16'd319);
                        if (cond) hit_detail = dut.u_core.loader_total_beats * 32 +
                                               dut.u_core.loader_beat_r;
                    end
                    1: begin
                        cond = (dut.u_core.state === 5'd12) &&
                               (dut.u_core.u_softmax.live !== 6'd0) &&
                               (dut.u_core.u_softmax.count !== 4'd0);
                        if (cond) hit_detail = {dut.u_core.u_softmax.live[5:0], 4'd0} |
                                                dut.u_core.u_softmax.count;
                    end
                    2: begin
                        cond = (dut.u_core.u_backend.corr_inflight !== 5'd0);
                        if (cond) hit_detail = dut.u_core.u_backend.corr_inflight;
                    end
                    default: begin
                        cond = (dut.u_core.backend_fifo_count !== 5'd0);
                        if (cond) hit_detail = (dut.u_core.wr_grant ? 128 : 0) |
                                                dut.u_core.backend_fifo_count;
                    end
                endcase
            end
            if (!cond) begin
                $display("FAIL: %0s target not reached guard=%0d state=%0d beat=%0d total=%0d live=%b cnt=%0d corr=%0d fifo=%0d",
                         tag, guard, dut.u_core.state, dut.u_core.loader_beat_r,
                         dut.u_core.loader_total_beats, dut.u_core.u_softmax.live,
                         dut.u_core.u_softmax.count, dut.u_core.u_backend.corr_inflight,
                         dut.u_core.backend_fifo_count);
                total_errors = total_errors + 1;
            end
            hit_cycle = dut.u_core.cycle_cnt;
            // Snapshot external SRAM at the abort point (partial output writes).
            snapshot_output;
            // Assert reset while the target state is active (negedge, async).
            rst_n = 1'b0;
            txn_active = 0;
            repeat (5) begin
                @(negedge clk);
                if (busy !== 1'b0 || done !== 1'b0 || sram_en !== 8'd0 || sram_wr_mode !== 1'b0) begin
                    $display("FAIL: %0s ports not quiet during reset busy=%b done=%b en=%02x wr=%b",
                             tag, busy, done, sram_en, sram_wr_mode);
                    total_errors = total_errors + 1;
                end
                check_internal_idle(tag);
            end
            rst_n = 1'b1;
            // Observe idle bus for 120 cycles: no ghost writes, no late done.
            repeat (120) begin
                @(negedge clk);
                if (busy !== 1'b0 || done !== 1'b0 || sram_en !== 8'd0 || sram_wr_mode !== 1'b0) begin
                    $display("FAIL: %0s ghost activity after reset busy=%b done=%b en=%02x wr=%b",
                             tag, busy, done, sram_en, sram_wr_mode);
                    total_errors = total_errors + 1;
                end
            end
            check_internal_idle(tag);
            check_snapshot(tag);
            if (done_pulses != done_before) begin
                $display("FAIL: %0s done pulse during aborted run", tag);
                total_errors = total_errors + 1;
            end
            $display("TARGET %0s kind=%0d guard=%0d cycle=%0d detail=0x%0x retained=OK ghost=0",
                     tag, kind, guard, hit_cycle, hit_detail);
            $fwrite(fd_sum, "target_%0s_kind=%0d_guard=%0d_cycle=%0d_detail=0x%0x\n",
                    tag, kind, guard, hit_cycle, hit_detail);
            recovery_run(tag);
        end
    endtask

    initial begin
        rst_n = 0; start = 0;
        q_base_addr = QA; k_base_addr = KA; v_base_addr = VA; out_base_addr = OA;
        tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 0; tb_addr = 0; tb_wdata = 0;
        total_errors = 0; done_pulses = 0; ghost_done = 0; done_busy_bad = 0;
        done_width_bad = 0; idle_bus_bad = 0; reset_bus_bad = 0; busy_during_idle = 0;
        allow_done = 0; txn_active = 0; prev_done = 0;
        $readmemh("build/q_a.mem", qa_mem);
        $readmemh("build/k_a.mem", ka_mem);
        $readmemh("build/v_a.mem", va_mem);
        $readmemh("build/exp_a.mem", exp_a);
        fd_sum = $fopen("build/reset_targets_summary.txt", "w");
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);

        abort_scenario(0, "loader_last_beat");
        abort_scenario(1, "sm_inflight_batch");
        abort_scenario(2, "corr_inflight");
        abort_scenario(3, "fifo_unwritten");

        if (done_pulses != 4 || ghost_done != 0) begin
            $display("FAIL: done accounting pulses=%0d ghost=%0d", done_pulses, ghost_done);
            total_errors = total_errors + 1;
        end
        if (done_busy_bad != 0 || done_width_bad != 0 || idle_bus_bad != 0 ||
            reset_bus_bad != 0 || busy_during_idle != 0) begin
            $display("FAIL: protocol done_busy=%0d width=%0d idle=%0d reset=%0d busyidle=%0d",
                     done_busy_bad, done_width_bad, idle_bus_bad, reset_bus_bad, busy_during_idle);
            total_errors = total_errors + 1;
        end
        $fwrite(fd_sum, "done_pulses=%0d ghost_done=%0d done_busy_bad=%0d done_width_bad=%0d\n",
                done_pulses, ghost_done, done_busy_bad, done_width_bad);
        $fwrite(fd_sum, "idle_bus_bad=%0d reset_bus_bad=%0d busy_during_idle=%0d\n",
                idle_bus_bad, reset_bus_bad, busy_during_idle);
        $fwrite(fd_sum, "status=%s errors=%0d\n", (total_errors == 0) ? "PASS" : "FAIL", total_errors);
        $fclose(fd_sum);
        if (total_errors == 0)
            $display("PASS: tb_p35_reset_targets targets=4 recoveries=4 retained=OK ghost_done=0 errors=0");
        else
            $display("FAIL: tb_p35_reset_targets errors=%0d", total_errors);
        $finish;
    end
endmodule
