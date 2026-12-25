`timescale 1ns/1ps
// Directed FIFO/head test for the V4-H p3_backend implementation.
// A module-level legal CORR stream is applied at the VPU-output boundary so
// the real p3_backend FIFO arrays, pointers, count, head mirror and output
// mapping execute unchanged.  corr_inflight is held at zero because the
// inverse pipeline is idle in this FIFO-focused fixture; est_* are kept
// forced valid to reduce stale-estimate debug traffic; the fixture does not
// assert dbg_err_est_stale because est_f_arr cannot be forced per-element.
// Every enqueue/dequeue edge and every output payload is checked against an
// independent reference queue.
module tb_p36_backend_h;
    reg clk = 0;
    reg rst_n = 0;
    always #5 clk = ~clk;

    reg grp_start = 0;
    reg grp_qb = 0;
    reg out_ready = 0;

    wire out_valid;
    wire out_qb;
    wire [1:0] out_f;
    wire [2:0] out_row;
    wire [127:0] out_o;
    wire [4:0] fifo_count_o;
    wire norm_done_seen_o, grp_idle_o, inv_busy_o;

    // Legal payload injected at the VPU output boundary.
    reg vpu_f_valid = 0;
    reg vpu_f_qb = 0;
    reg [2:0] vpu_f_row = 0;
    reg [127:0] vpu_f_o = 0;

    p3_backend dut (
        .clk(clk), .rst_n(rst_n),
        .grp_start(grp_start), .grp_qb(grp_qb),
        .sm_valid(1'b0), .sm_qb(1'b0), .sm_kb(1'b0), .sm_row(3'd0),
        .sm_alpha(16'd0), .sm_dblock(19'd0),
        .pv_valid(1'b0), .pv_ready(),
        .pv_qb(1'b0), .pv_kb(1'b0), .pv_f(2'd0), .pv_row(3'd0), .pv_data(296'd0),
        .out_valid(out_valid), .out_ready(out_ready),
        .out_qb(out_qb), .out_f(out_f), .out_row(out_row), .out_o(out_o),
        .fifo_count_o(fifo_count_o),
        .norm_done_seen_o(norm_done_seen_o), .grp_idle_o(grp_idle_o), .inv_busy_o(inv_busy_o),
        .dbg_fifo_peak(), .dbg_vpu_mul_lanes(), .dbg_vpu_bypass_lanes(), .dbg_vpu_zero_lanes(),
        .dbg_vpu_beats_mode0(), .dbg_vpu_beats_mode1(), .dbg_vpu_beats_mode2(), .dbg_vpu_beats_mode3(),
        .dbg_hist_writes(), .dbg_u1_writes(), .dbg_u_merges(), .dbg_corr_enq(),
        .dbg_err_u_overflow(), .dbg_err_d_range(), .dbg_err_u_collision(),
        .dbg_err_fifo(), .dbg_err_est_stale(), .dbg_err_hist_stale(), .dbg_err_seq(),
        .dbg_inv_tx_count(), .dbg_inv_even_out(), .dbg_inv_odd_out(), .dbg_inv_r_valid(),
        .ev_d_valid(), .ev_d_qb(), .ev_d_data(),
        .ev_inv_valid(), .ev_inv_qb(), .ev_inv_r(),
        .ev_merge_valid(), .ev_merge_qb(), .ev_merge_f(), .ev_merge_row(), .ev_merge_u(),
        .ev_corr_valid(), .ev_corr_qb(), .ev_corr_f(), .ev_corr_row(), .ev_corr_q0(),
        .ev_corr_r0(), .ev_corr_fixup(), .ev_corr_q(), .ev_corr_r(), .ev_corr_y(),
        .ev_corr_sat(), .ev_corr_o(), .ev_corr_err()
    );

    integer errors = 0;
    integer checks = 0;
    integer total_push = 0;
    integer total_pop = 0;
    integer seq = 0;
    integer i;
    reg [133:0] refq [0:31];
    integer ref_len = 0;
    integer stall_run = 0;
    reg full_seen = 0;
    reg mon_en = 0;

    integer cov_empty_nonempty = 0;
    integer cov_depth1_swap = 0;
    integer cov_depth2_swap = 0;
    integer cov_long_bp = 0;
    integer cov_full_recovery = 0;
    integer cov_full_reinit = 0;
    integer cov_rd_wrap = 0;
    integer cov_wr_wrap = 0;
    integer cov_last_pop = 0;
    integer cov_group_switch = 0;
    integer cov_reset_inflight = 0;
    integer cov_next_rd_head = 0;
    integer cov_bypass_head = 0;
    integer cov_head_direct = 0;

    wire [133:0] head_bundle = {out_qb, out_f, out_row, out_o};
    wire [133:0] vpu_bundle = {vpu_f_qb, 2'd0, vpu_f_row, vpu_f_o};
    wire vpu_corr_force = vpu_f_valid;

    task fail(input [8*96-1:0] msg);
        begin
            errors = errors + 1;
            if (errors <= 40)
                $display("FAIL cycle=%0t len=%0d count=%0d msg=%0s", $time, ref_len, dut.fifo_count, msg);
        end
    endtask

    function [127:0] gen_o(input integer s);
        reg [31:0] w;
        begin
            w = 32'hC0DE0000 + s * 32'd257;
            gen_o = {w, w ^ 32'h11112222, w ^ 32'h33334444, w ^ 32'h55556666};
        end
    endfunction

    // Independent reference queue and comparator: sample pre-edge state,
    // apply the same enqueue/dequeue decision, then compare post-edge state.
    always @(posedge clk) begin : mon_blk
        reg push_pre, pop_pre;
        reg [133:0] payload;
        integer old_len;
        integer k;
        if (rst_n) begin
            push_pre = vpu_f_valid && (dut.fifo_count < 5'd16) && !grp_start;
            pop_pre = (dut.fifo_count != 5'd0) && out_ready && !grp_start;
            payload = vpu_bundle;
            old_len = ref_len;

            if (mon_en && !grp_start) begin
                checks = checks + 1;
                if ({out_qb, out_f, out_row, out_o} !== dut.head)
                    fail("output bundle does not equal head mirror");
                if (ref_len > 0) begin
                    if (out_valid !== 1'b1) fail("out_valid low with queued item");
                    if (head_bundle !== refq[0]) fail("pre-edge head differs from reference head");
                    cov_head_direct = cov_head_direct + 1;
                end else if (out_valid !== 1'b0) begin
                    fail("out_valid high on empty queue");
                end
                if (fifo_count_o !== ref_len[4:0])
                    fail("fifo_count differs from reference length before edge");

                if (ref_len == 0 && push_pre) cov_empty_nonempty = cov_empty_nonempty + 1;
                if (old_len == 1 && pop_pre && push_pre)
                    cov_depth1_swap = cov_depth1_swap + 1;
                if (old_len >= 2 && pop_pre && push_pre)
                    cov_depth2_swap = cov_depth2_swap + 1;
                if (old_len == 1 && pop_pre && !push_pre)
                    cov_last_pop = cov_last_pop + 1;
                if (old_len == 16 && pop_pre)
                    cov_full_reinit = cov_full_reinit + 1;
                if (push_pre && (old_len == 0 || (old_len == 1 && pop_pre)))
                    cov_bypass_head = cov_bypass_head + 1;
                if (pop_pre && old_len > 1)
                    cov_next_rd_head = cov_next_rd_head + 1;
                if (dut.fifo_rd == 4'd15 && pop_pre) cov_rd_wrap = cov_rd_wrap + 1;
                if (dut.fifo_wr == 4'd15 && push_pre) cov_wr_wrap = cov_wr_wrap + 1;
                if (full_seen && push_pre && old_len == 15)
                    cov_full_recovery = cov_full_recovery + 1;
            end
            if (mon_en && grp_start) begin
                cov_group_switch = cov_group_switch + 1;
                if (dut.fifo_count != 5'd0) begin
                    // Group switch with queued data is a protocol error case;
                    // this directed test only switches an empty queue.
                    fail("group switch with nonempty FIFO in directed test");
                end
            end

            if (!rst_n || grp_start) begin
                ref_len = 0;
                full_seen = 0;
            end else begin
                if (pop_pre) begin
                    if (ref_len <= 0) begin
                        fail("pop from empty reference queue");
                    end else begin
                        for (k = 0; k < ref_len - 1; k = k + 1)
                            refq[k] = refq[k + 1];
                        ref_len = ref_len - 1;
                        total_pop = total_pop + 1;
                    end
                end
                if (push_pre) begin
                    if (ref_len >= 32) begin
                        fail("reference queue overflow");
                    end else begin
                        refq[ref_len] = payload;
                        ref_len = ref_len + 1;
                        total_push = total_push + 1;
                    end
                end
            end

            if (out_valid && !out_ready) begin
                stall_run = stall_run + 1;
                if (stall_run >= 12) cov_long_bp = 1;
            end else begin
                stall_run = 0;
            end

            #1;
            if (!rst_n) begin
                if (out_valid !== 1'b0) fail("out_valid high during reset");
                if (dut.fifo_count !== 5'd0) fail("fifo_count nonzero during reset");
            end else if (mon_en && grp_start) begin
                if (out_valid !== 1'b0) fail("out_valid high after group start");
                if (dut.fifo_count !== 5'd0) fail("fifo_count nonzero after group start");
                if (dut.fifo_rd !== 4'd0 || dut.fifo_wr !== 4'd0)
                    fail("FIFO pointers not zero after group start");
            end else if (mon_en) begin
                if (dut.fifo_count !== ref_len[4:0])
                    fail("post-edge fifo_count differs from reference length");
                if (out_valid !== (ref_len > 0))
                    fail("post-edge out_valid wrong");
                if (ref_len > 0) begin
                    if (head_bundle !== refq[0])
                        fail("post-edge output head differs from reference head");
                    if (head_bundle !== dut.head)
                        fail("post-edge outputs do not mirror head");
                end
                if (dut.fifo_count == 5'd16) full_seen = 1;
                if (dut.fifo_count_o !== ref_len[4:0])
                    fail("fifo_count_o differs from reference length after edge");
            end
        end else begin
            if (mon_en && ref_len > 0)
                cov_reset_inflight = cov_reset_inflight + 1;
            ref_len = 0;
            full_seen = 0;
            stall_run = 0;
            #1;
            if (out_valid !== 1'b0) fail("out_valid high while reset asserted");
            if (dut.fifo_count !== 5'd0) fail("fifo_count nonzero while reset asserted");
        end
    end

    task drive_cycle(input push, input qb, input [2:0] row, input [127:0] o, input pop);
        begin
            @(negedge clk);
            vpu_f_valid = push;
            vpu_f_qb = qb;
            vpu_f_row = row;
            vpu_f_o = o;
            out_ready = pop;
            @(posedge clk); #2;
        end
    endtask

    task push_item(input qb, input [2:0] row);
        begin
            seq = seq + 1;
            drive_cycle(1'b1, qb, row, gen_o(seq), 1'b0);
        end
    endtask

    task pop_item;
        begin
            drive_cycle(1'b0, 1'b0, 3'd0, 128'd0, 1'b1);
        end
    endtask

    task idle_cycle;
        begin
            drive_cycle(1'b0, 1'b0, 3'd0, 128'd0, 1'b0);
        end
    endtask

    task pulse_group_start(input qb);
        begin
            @(negedge clk);
            vpu_f_valid = 1'b0;
            out_ready = 1'b0;
            grp_start = 1'b1;
            grp_qb = qb;
            @(posedge clk); #2;
            @(negedge clk);
            grp_start = 1'b0;
        end
    endtask

    integer n;
    reg [127:0] held_o;
    reg [133:0] held_head;

    initial begin
        reg [133:0] qsave [0:31];
        integer qn;

        force dut.vpu_out_valid = vpu_corr_force;
        force dut.vpu_out_mode = 2'd3;
        force dut.vpu_out_qb = vpu_f_qb;
        force dut.vpu_out_f = 2'd0;
        force dut.vpu_out_row = vpu_f_row;
        force dut.vpu_out_o = vpu_f_o;
        force dut.corr_inflight = 5'd0;
        force dut.est_valid = 8'hff;

        rst_n = 1'b0;
        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);
        mon_en = 1'b1;
        pulse_group_start(1'b0);

        // 1) Empty -> nonempty, long backpressure stability, last-item pop.
        push_item(1'b0, 3'd0);
        repeat (14) idle_cycle;
        if (out_valid !== 1'b1 || head_bundle !== refq[0])
            fail("output not stable under long backpressure");
        pop_item;
        if (out_valid !== 1'b0 || dut.fifo_count !== 5'd0)
            fail("last pop did not empty FIFO");

        // 2) Depth-1 same-cycle push+pop exchange.
        push_item(1'b0, 3'd1);
        seq = seq + 1;
        drive_cycle(1'b1, 1'b1, 3'd2, gen_o(seq), 1'b1);
        if (out_valid !== 1'b1 || head_bundle !== refq[0] || dut.fifo_count !== 5'd1)
            fail("depth-1 same-cycle exchange head/count wrong");
        pop_item;

        // 3) Depth>=2 same-cycle push+pop exchange.
        push_item(1'b0, 3'd3);
        push_item(1'b1, 3'd4);
        seq = seq + 1;
        drive_cycle(1'b1, 1'b0, 3'd5, gen_o(seq), 1'b1);
        if (out_valid !== 1'b1 || head_bundle !== refq[0] || dut.fifo_count !== 5'd2)
            fail("depth-2 same-cycle exchange head/count wrong");
        pop_item;
        pop_item;

        // 4) Fill to 16 (wr wrap 15->0), long backpressure, pop/full recovery,
        //    resume push at depth 15, then drain (rd wrap 15->0, last item).
        pulse_group_start(1'b1);
        for (n = 0; n < 16; n = n + 1)
            push_item(n[0], n[2:0]);
        if (dut.fifo_count !== 5'd16 || out_valid !== 1'b1)
            fail("FIFO did not reach full 16");
        held_head = head_bundle;
        held_o = out_o;
        for (n = 0; n < 16; n = n + 1) begin
            idle_cycle;
            if (out_valid !== 1'b1 || head_bundle !== held_head || out_o !== held_o)
                fail("full FIFO head changed under backpressure");
        end
        pop_item;
        if (dut.fifo_count !== 5'd15)
            fail("FIFO did not drop to 15 after pop");
        push_item(1'b1, 3'd6);
        if (dut.fifo_count !== 5'd16)
            fail("FIFO did not recover to 16 after resume push");
        for (n = 0; n < 16; n = n + 1)
            pop_item;
        if (out_valid !== 1'b0 || dut.fifo_count !== 5'd0)
            fail("FIFO not empty after full drain");

        // 5) Group switch clears pointer state and presents fresh data.
        pulse_group_start(1'b0);
        idle_cycle;
        if (out_valid !== 1'b0) fail("ghost output after group switch");
        push_item(1'b1, 3'd7);
        if (out_valid !== 1'b1 || head_bundle !== refq[0])
            fail("new group output head wrong");
        pop_item;

        // 6) Reset with items in flight: queue must clear and no ghost output.
        push_item(1'b0, 3'd1);
        push_item(1'b0, 3'd2);
        push_item(1'b1, 3'd3);
        push_item(1'b1, 3'd4);
        @(negedge clk);
        vpu_f_valid = 1'b0;
        out_ready = 1'b0;
        rst_n = 1'b0;
        repeat (3) @(negedge clk);
        if (out_valid !== 1'b0 || dut.fifo_count !== 5'd0)
            fail("FIFO not cleared during in-flight reset");
        rst_n = 1'b1;
        @(negedge clk);
        if (out_valid !== 1'b0) fail("ghost output after reset release");
        pulse_group_start(1'b0);
        push_item(1'b0, 3'd0);
        pop_item;

        // Snapshot queue for final summary coverage assertions.
        qn = ref_len;
        for (n = 0; n < qn; n = n + 1)
            qsave[n] = refq[n];

        if (cov_empty_nonempty < 1 || cov_depth1_swap < 1 || cov_depth2_swap < 1 ||
            cov_long_bp < 1 || cov_full_reinit < 1 || cov_full_recovery < 1 ||
            cov_rd_wrap < 1 || cov_wr_wrap < 1 || cov_last_pop < 1 ||
            cov_group_switch < 1 || cov_reset_inflight < 1 ||
            cov_next_rd_head < 1 || cov_bypass_head < 1)
            fail("required FIFO coverage event missing");

        if (errors == 0) begin
            $display("PASS: tb_p36_backend_h checks=%0d pushes=%0d pops=%0d errors=0 fixture=module_level_forced_vpu_corr_boundary corr_inflight_held_zero=1",
                     checks, total_push, total_pop);
            $display("COVERAGE empty_to_nonempty=%0d depth1_same_swap=%0d depth2plus_same_swap=%0d long_backpressure=%0d full16_pop=%0d full16_resume_push=%0d rd15_to_0=%0d wr15_to_0=%0d last_pop=%0d group_switch=%0d reset_inflight=%0d next_rd_head=%0d bypass_head=%0d head_direct_checks=%0d",
                     cov_empty_nonempty, cov_depth1_swap, cov_depth2_swap, cov_long_bp,
                     cov_full_reinit, cov_full_recovery, cov_rd_wrap, cov_wr_wrap,
                     cov_last_pop, cov_group_switch, cov_reset_inflight,
                     cov_next_rd_head, cov_bypass_head, cov_head_direct);
        end else begin
            $display("FAIL: tb_p36_backend_h errors=%0d checks=%0d pushes=%0d pops=%0d",
                     errors, checks, total_push, total_pop);
        end
        release dut.vpu_out_valid;
        release dut.vpu_out_mode;
        release dut.vpu_out_qb;
        release dut.vpu_out_f;
        release dut.vpu_out_row;
        release dut.vpu_out_o;
        release dut.corr_inflight;
        release dut.est_valid;
        $finish;
    end
endmodule
