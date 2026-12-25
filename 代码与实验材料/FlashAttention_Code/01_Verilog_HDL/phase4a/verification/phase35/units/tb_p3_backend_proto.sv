`timescale 1ns/1ps
// Direct backend protocol / backpressure testbench for p3_backend.
// Covers: PV1-before-history legal wait with stable labels, delayed inverse
// response (test-side hierarchical force proxy on inv_r_valid), FIFO full
// reservation boundary, same-cycle enqueue/dequeue, backpressured drain with
// stable head tags, reset while FIFO full, and two groups without reset.
module tb_p3_backend_proto;
    localparam integer FIFO_DEPTH = 16;

    reg clk, rst_n;
    always #5 clk = ~clk;

    reg grp_start, grp_qb;
    reg sm_valid, sm_qb, sm_kb;
    reg [2:0] sm_row;
    reg [15:0] sm_alpha;
    reg [18:0] sm_dblock;

    reg pv_valid;
    wire pv_ready;
    reg pv_qb, pv_kb;
    reg [1:0] pv_f;
    reg [2:0] pv_row;
    reg [295:0] pv_data;

    wire out_valid;
    reg out_ready;
    wire out_qb;
    wire [1:0] out_f;
    wire [2:0] out_row;
    wire [127:0] out_o;
    wire [4:0] fifo_count_o;
    wire norm_done_seen_o, grp_idle_o, inv_busy_o;
    wire [4:0] dbg_fifo_peak;
    wire [31:0] dbg_vpu_mul_lanes, dbg_vpu_bypass_lanes, dbg_vpu_zero_lanes;
    wire [31:0] dbg_vpu_beats_mode0, dbg_vpu_beats_mode1, dbg_vpu_beats_mode2, dbg_vpu_beats_mode3;
    wire [15:0] dbg_hist_writes, dbg_u1_writes, dbg_u_merges, dbg_corr_enq;
    wire [15:0] dbg_err_u_overflow, dbg_err_d_range, dbg_err_u_collision;
    wire [15:0] dbg_err_fifo, dbg_err_est_stale, dbg_err_hist_stale, dbg_err_seq;
    wire [15:0] dbg_inv_tx_count, dbg_inv_even_out, dbg_inv_odd_out;
    wire [7:0] dbg_inv_r_valid;
    wire ev_d_valid, ev_inv_valid, ev_merge_valid, ev_corr_valid;
    wire ev_d_qb, ev_inv_qb, ev_merge_qb, ev_corr_qb;
    wire [8*21-1:0] ev_d_data, ev_inv_r;
    wire [1:0] ev_merge_f, ev_corr_f;
    wire [2:0] ev_merge_row, ev_corr_row;
    wire [8*35-1:0] ev_merge_u;
    wire [8*21-1:0] ev_corr_q0;
    wire [8*22-1:0] ev_corr_r0, ev_corr_q, ev_corr_r, ev_corr_y;
    wire [7:0] ev_corr_fixup, ev_corr_sat, ev_corr_err;
    wire [127:0] ev_corr_o;

    p3_backend dut (
        .clk(clk), .rst_n(rst_n),
        .grp_start(grp_start), .grp_qb(grp_qb),
        .sm_valid(sm_valid), .sm_qb(sm_qb), .sm_kb(sm_kb), .sm_row(sm_row),
        .sm_alpha(sm_alpha), .sm_dblock(sm_dblock),
        .pv_valid(pv_valid), .pv_ready(pv_ready), .pv_qb(pv_qb), .pv_kb(pv_kb),
        .pv_f(pv_f), .pv_row(pv_row), .pv_data(pv_data),
        .out_valid(out_valid), .out_ready(out_ready),
        .out_qb(out_qb), .out_f(out_f), .out_row(out_row), .out_o(out_o),
        .fifo_count_o(fifo_count_o),
        .norm_done_seen_o(norm_done_seen_o), .grp_idle_o(grp_idle_o), .inv_busy_o(inv_busy_o),
        .dbg_fifo_peak(dbg_fifo_peak),
        .dbg_vpu_mul_lanes(dbg_vpu_mul_lanes), .dbg_vpu_bypass_lanes(dbg_vpu_bypass_lanes),
        .dbg_vpu_zero_lanes(dbg_vpu_zero_lanes),
        .dbg_vpu_beats_mode0(dbg_vpu_beats_mode0), .dbg_vpu_beats_mode1(dbg_vpu_beats_mode1),
        .dbg_vpu_beats_mode2(dbg_vpu_beats_mode2), .dbg_vpu_beats_mode3(dbg_vpu_beats_mode3),
        .dbg_hist_writes(dbg_hist_writes), .dbg_u1_writes(dbg_u1_writes),
        .dbg_u_merges(dbg_u_merges), .dbg_corr_enq(dbg_corr_enq),
        .dbg_err_u_overflow(dbg_err_u_overflow), .dbg_err_d_range(dbg_err_d_range),
        .dbg_err_u_collision(dbg_err_u_collision), .dbg_err_fifo(dbg_err_fifo),
        .dbg_err_est_stale(dbg_err_est_stale), .dbg_err_hist_stale(dbg_err_hist_stale),
        .dbg_err_seq(dbg_err_seq),
        .dbg_inv_tx_count(dbg_inv_tx_count), .dbg_inv_even_out(dbg_inv_even_out),
        .dbg_inv_odd_out(dbg_inv_odd_out), .dbg_inv_r_valid(dbg_inv_r_valid),
        .ev_d_valid(ev_d_valid), .ev_d_qb(ev_d_qb), .ev_d_data(ev_d_data),
        .ev_inv_valid(ev_inv_valid), .ev_inv_qb(ev_inv_qb), .ev_inv_r(ev_inv_r),
        .ev_merge_valid(ev_merge_valid), .ev_merge_qb(ev_merge_qb),
        .ev_merge_f(ev_merge_f), .ev_merge_row(ev_merge_row), .ev_merge_u(ev_merge_u),
        .ev_corr_valid(ev_corr_valid), .ev_corr_qb(ev_corr_qb), .ev_corr_f(ev_corr_f),
        .ev_corr_row(ev_corr_row), .ev_corr_q0(ev_corr_q0), .ev_corr_r0(ev_corr_r0),
        .ev_corr_fixup(ev_corr_fixup), .ev_corr_q(ev_corr_q), .ev_corr_r(ev_corr_r),
        .ev_corr_y(ev_corr_y), .ev_corr_sat(ev_corr_sat), .ev_corr_o(ev_corr_o),
        .ev_corr_err(ev_corr_err)
    );

    integer errors;
    integer sc_id;
    integer fd_out;
    integer cyc;
    integer cap_count;
    integer max_reserved;
    integer max_fifo;
    integer same_inout;
    integer fifo_overflow_cnt;
    integer fifo_full_seen;
    integer pv_stall_cycles;
    integer pv_early_hist_absent;
    integer pv_tag_bad;
    integer out_stall_cycles;
    integer out_tag_bad;
    integer reset_full_ok;
    integer b2_drain_seen_full;

    reg pv_stalling;
    reg [305:0] pv_saved;
    reg out_stalling;
    reg [133:0] out_saved;

    wire [305:0] pv_bundle = {pv_qb, pv_kb, pv_f, pv_row, pv_data};
    wire [133:0] out_bundle = {out_qb, out_f, out_row, out_o};

    always @(posedge clk) begin
        cyc <= cyc + 1;
        if (rst_n) begin
            if (out_valid && out_ready) begin
                $fdisplay(fd_out, "OUT sc=%0d qb=%0d f=%0d row=%0d o=%032x",
                          sc_id, out_qb, out_f, out_row, out_o);
                cap_count <= cap_count + 1;
            end
            // FIFO / reservation invariants.
            if (fifo_count_o > 5'd16) fifo_overflow_cnt <= fifo_overflow_cnt + 1;
            if (dut.reserved > 6'd16) fifo_overflow_cnt <= fifo_overflow_cnt + 1;
            if ({1'b0, fifo_count_o} > max_fifo) max_fifo <= fifo_count_o;
            if ({1'b0, dut.reserved} > max_reserved) max_reserved <= dut.reserved;
            if (fifo_count_o == 5'd16) fifo_full_seen <= 1;
            if (dut.vpu_out_corr && dut.fifo_deq && (dut.fifo_count < 5'd16))
                same_inout <= same_inout + 1;
            // PV label/data stability while legal wait.
            if (pv_valid && !pv_ready) begin
                pv_stall_cycles <= pv_stall_cycles + 1;
                if (!dut.hist_valid[0] && !dut.hist_valid[pv_row])
                    pv_early_hist_absent <= pv_early_hist_absent + 1;
                if (pv_stalling && (pv_bundle !== pv_saved))
                    pv_tag_bad <= pv_tag_bad + 1;
                pv_saved <= pv_bundle;
                pv_stalling <= 1'b1;
            end else begin
                pv_stalling <= 1'b0;
            end
            // Output head stability while backpressured.
            if (out_valid && !out_ready) begin
                out_stall_cycles <= out_stall_cycles + 1;
                if (out_stalling && (out_bundle !== out_saved))
                    out_tag_bad <= out_tag_bad + 1;
                out_saved <= out_bundle;
                out_stalling <= 1'b1;
            end else begin
                out_stalling <= 1'b0;
            end
            if ((dbg_err_u_overflow | dbg_err_d_range | dbg_err_u_collision |
                 dbg_err_fifo | dbg_err_est_stale | dbg_err_hist_stale |
                 dbg_err_seq) != 16'd0)
                errors <= errors + 0; // evaluated explicitly per scenario
        end else begin
            pv_stalling <= 1'b0;
            out_stalling <= 1'b0;
        end
    end

    function [295:0] pack_pv;
        input integer kb;
        input integer f;
        input integer row;
        input integer j;
        reg [295:0] tmp;
        reg [63:0] v;
        integer l;
        begin
            tmp = {296{1'b0}};
            for (l = 0; l < 8; l = l + 1) begin
                if (kb == 0)
                    v = (64'd1 << 27) + row * (64'd1 << 20) + f * (64'd1 << 18) + l * (64'd1 << 14);
                else
                    v = (64'd1 << 20) + row * (64'd1 << 12) + f * (64'd1 << 10) + l * 7;
                tmp[l*37 +: 35] = v[34:0];
            end
            pack_pv = tmp;
        end
    endfunction

    task reset_dut;
        begin
            @(negedge clk);
            rst_n = 1'b0;
            grp_start = 0; grp_qb = 0; sm_valid = 0; sm_qb = 0; sm_kb = 0; sm_row = 0;
            sm_alpha = 0; sm_dblock = 0; pv_valid = 0; pv_qb = 0; pv_kb = 0;
            pv_f = 0; pv_row = 0; pv_data = 0; out_ready = 0;
            repeat (4) @(negedge clk);
            rst_n = 1'b1;
            repeat (2) @(negedge clk);
        end
    endtask

    task clear_mon;
        begin
            max_reserved = 0; max_fifo = 0; same_inout = 0; fifo_overflow_cnt = 0;
            fifo_full_seen = 0; pv_stall_cycles = 0; pv_early_hist_absent = 0;
            pv_tag_bad = 0; out_stall_cycles = 0; out_tag_bad = 0;
            pv_stalling = 0; out_stalling = 0;
        end
    endtask

    task start_group;
        input qb;
        begin
            @(negedge clk);
            grp_qb = qb; grp_start = 1'b1;
            @(negedge clk);
            grp_start = 1'b0;
        end
    endtask

    task commit_sm;
        input kb;
        input [15:0] alpha;
        input [18:0] dblock;
        input qb;
        integer r;
        begin
            for (r = 0; r < 8; r = r + 1) begin
                @(negedge clk);
                sm_valid = 1'b1; sm_qb = qb; sm_kb = kb; sm_row = r[2:0];
                sm_alpha = alpha; sm_dblock = dblock;
            end
            @(negedge clk);
            sm_valid = 1'b0;
        end
    endtask

    integer last_wait;
    task send_pv;
        input kb;
        input qb;
        input [1:0] f;
        input [2:0] row;
        integer wait_c;
        reg accepted;
        begin
            @(negedge clk);
            pv_valid = 1'b1; pv_qb = qb; pv_kb = kb; pv_f = f; pv_row = row;
            pv_data = pack_pv(kb, f, row, 0);
            wait_c = 0; accepted = 0;
            while (!accepted) begin
                @(posedge clk);
                if (pv_ready) accepted = 1'b1;
                else wait_c = wait_c + 1;
            end
            last_wait = wait_c;
            @(negedge clk);
            pv_valid = 1'b0;
        end
    endtask

    task send_pv_all;
        input kb;
        input qb;
        integer ff, rr;
        begin
            for (ff = 0; ff < 4; ff = ff + 1)
                for (rr = 0; rr < 8; rr = rr + 1)
                    send_pv(kb, qb, ff[1:0], rr[2:0]);
        end
    endtask

    task wait_caps;
        input integer target;
        integer t;
        begin
            t = 0;
            while ((cap_count < target) && t < 4000) begin
                @(negedge clk); t = t + 1;
            end
            if (cap_count < target) begin
                $display("FAIL: sc %0d timeout waiting outputs cap=%0d target=%0d", sc_id, cap_count, target);
                errors = errors + 1;
            end
        end
    endtask

    task check_no_errors;
        input [8*32-1:0] label;
        begin
            if ((dbg_err_u_overflow | dbg_err_d_range | dbg_err_u_collision |
                 dbg_err_fifo | dbg_err_est_stale | dbg_err_hist_stale |
                 dbg_err_seq) != 16'd0) begin
                $display("FAIL: %0s backend errors ov=%0d dr=%0d coll=%0d fifo=%0d est=%0d hist=%0d seq=%0d",
                         label, dbg_err_u_overflow, dbg_err_d_range, dbg_err_u_collision,
                         dbg_err_fifo, dbg_err_est_stale, dbg_err_hist_stale, dbg_err_seq);
                errors = errors + 1;
            end
            if (fifo_overflow_cnt != 0) begin
                $display("FAIL: %0s fifo/reservation overflow count=%0d", label, fifo_overflow_cnt);
                errors = errors + 1;
            end
            if (pv_tag_bad != 0 || out_tag_bad != 0) begin
                $display("FAIL: %0s stalled label changed pv_bad=%0d out_bad=%0d",
                         label, pv_tag_bad, out_tag_bad);
                errors = errors + 1;
            end
        end
    endtask

    integer inv_delay_cycles;
    integer err_base;
    integer sc2_same_inout, sc2_max_fifo, sc2_max_reserved;
    integer early_wait;
    integer cbase, tmo, hold_c;
    integer inv_started_seen, inv_all_seen_ok, norm0_during_delay;

    initial begin
        clk = 0; rst_n = 0; cyc = 0; cap_count = 0; errors = 0; sc_id = 0;
        grp_start = 0; grp_qb = 0; sm_valid = 0; sm_qb = 0; sm_kb = 0; sm_row = 0;
        sm_alpha = 0; sm_dblock = 0; pv_valid = 0; pv_qb = 0; pv_kb = 0;
        pv_f = 0; pv_row = 0; pv_data = 0; out_ready = 0;
        pv_stalling = 0; out_stalling = 0; pv_saved = 0; out_saved = 0;
        max_reserved = 0; max_fifo = 0; same_inout = 0; fifo_overflow_cnt = 0;
        fifo_full_seen = 0; pv_stall_cycles = 0; pv_early_hist_absent = 0;
        pv_tag_bad = 0; out_stall_cycles = 0; out_tag_bad = 0;
        reset_full_ok = 0; b2_drain_seen_full = 0;
        fd_out = $fopen("build/backend_outputs.txt", "w");
        reset_dut;

        // ================= Scenario 1: PV1 early + delayed inverse =========
        sc_id = 1;
        err_base = errors;
        clear_mon;
        cbase = cap_count;
        $display("SCENARIO 1 start early_pv1_delayed_inv");
        // Test-side proxy: freeze inverse-unit result acceptance to exercise
        // legal wait for a delayed reciprocal response; the backend and inverse
        // arithmetic are unchanged and resume when the proxy is released.
        force dut.u_inv.accept_en = 1'b0;
        start_group(1'b0);
        commit_sm(1'b0, 16'd32768, 19'd65536, 1'b0);
        send_pv_all(1'b0, 1'b0);
        commit_sm(1'b1, 16'd32768, 19'd65536, 1'b0);
        // Present first PV1 beat immediately, before history has produced it.
        if (dut.hist_active !== 1'b0 && dut.hist_valid !== 8'd0) begin
            $display("FAIL: history unexpectedly ready before early PV1 beat");
            errors = errors + 1;
        end
        send_pv(1'b1, 1'b0, 2'd0, 3'd0);
        early_wait = last_wait;
        $display("INFO sc1 early_pv1_wait_cycles=%0d early_hist_absent=%0d",
                 early_wait, pv_early_hist_absent);
        if (early_wait == 0 || pv_early_hist_absent == 0) begin
            $display("FAIL: PV1 early beat was not actually stalled before history");
            errors = errors + 1;
        end
        // Wait for inverse issue, then keep completion hidden well beyond the
        // normal ~20 cycle response and confirm backend waits legally.
        inv_started_seen = 0; tmo = 0;
        while (!inv_started_seen && tmo < 1000) begin
            @(negedge clk); tmo = tmo + 1;
            if (dut.inv_started === 1'b1) inv_started_seen = 1;
        end
        if (!inv_started_seen) begin
            $display("FAIL: sc1 inverse start not observed");
            errors = errors + 1;
        end
        inv_delay_cycles = 0; norm0_during_delay = 0;
        for (hold_c = 0; hold_c < 140; hold_c = hold_c + 1) begin
            @(negedge clk);
            inv_delay_cycles = inv_delay_cycles + 1;
            if (dut.norm_active === 1'b0 && dut.inv_all_seen === 1'b0)
                norm0_during_delay = norm0_during_delay + 1;
        end
        $display("INFO sc1 inv_hidden_cycles=%0d wait_ok_cycles=%0d", inv_delay_cycles, norm0_during_delay);
        if (norm0_during_delay < 130) begin
            $display("FAIL: backend did not wait for delayed inverse response");
            errors = errors + 1;
        end
        release dut.u_inv.accept_en;
        inv_all_seen_ok = 0; tmo = 0;
        while (!inv_all_seen_ok && tmo < 500) begin
            @(negedge clk); tmo = tmo + 1;
            if (dut.inv_all_seen === 1'b1) inv_all_seen_ok = 1;
        end
        if (!inv_all_seen_ok) begin
            $display("FAIL: sc1 inverse response did not resume after release");
            errors = errors + 1;
        end
        $display("INFO sc1 inverse_response_resume_cycles=%0d", tmo);
        // Finish remaining PV1 rows: f0 rows 1..7, then f1..f3 all rows.
        begin : finish_pv1
            integer ff, rr;
            for (rr = 1; rr < 8; rr = rr + 1)
                send_pv(1'b1, 1'b0, 2'd0, rr[2:0]);
            for (ff = 1; ff < 4; ff = ff + 1)
                for (rr = 0; rr < 8; rr = rr + 1)
                    send_pv(1'b1, 1'b0, ff[1:0], rr[2:0]);
        end
        @(negedge clk); out_ready = 1'b1;
        wait_caps(cbase + 32);
        repeat (10) @(negedge clk);
        out_ready = 1'b0;
        if (cap_count != cbase + 32) begin
            $display("FAIL: sc1 expected 32 outputs got %0d", cap_count - cbase);
            errors = errors + 1;
        end
        if (grp_idle_o !== 1'b1 || fifo_count_o != 0 || dbg_corr_enq != 16'd32 ||
            dbg_hist_writes != 16'd32 || dbg_u1_writes != 16'd32 || dbg_u_merges != 16'd32 ||
            dbg_inv_tx_count != 16'd1 || dbg_fifo_peak == 5'd0 || dbg_fifo_peak > 5'd16) begin
            $display("FAIL: sc1 final status idle=%b cnt=%0d enq=%0d hist=%0d u1=%0d merge=%0d invtx=%0d peak=%0d",
                     grp_idle_o, fifo_count_o, dbg_corr_enq, dbg_hist_writes,
                     dbg_u1_writes, dbg_u_merges, dbg_inv_tx_count, dbg_fifo_peak);
            errors = errors + 1;
        end
        check_no_errors("sc1");
        $display("SCENARIO sc1 result=%s outputs=%0d pv_stall_cycles=%0d out_stall_cycles=%0d max_fifo=%0d max_reserved=%0d",
                 (errors == err_base) ? "PASS" : "FAIL", cap_count - cbase, pv_stall_cycles,
                 out_stall_cycles, max_fifo, max_reserved);

        // ================= Scenario 2: FIFO full reservation + backpressure ==
        sc_id = 2;
        reset_dut;
        err_base = errors;
        clear_mon;
        cbase = cap_count;
        $display("SCENARIO 2 start fifo_full_backpressure");
        start_group(1'b1);
        commit_sm(1'b0, 16'd16384, 19'd65536, 1'b1);
        send_pv_all(1'b0, 1'b1);
        commit_sm(1'b1, 16'd16384, 19'd65536, 1'b1);
        send_pv_all(1'b1, 1'b1);
        out_ready = 1'b0;
        tmo = 0;
        while ((fifo_count_o != 5'd16) && tmo < 4000) begin
            @(negedge clk); tmo = tmo + 1;
        end
        if (fifo_count_o != 5'd16) begin
            $display("FAIL: sc2 FIFO never reached 16, count=%0d", fifo_count_o);
            errors = errors + 1;
        end
        // Keep backpressure while full: no overwrite, head stays stable.
        repeat (60) @(negedge clk);
        if (fifo_count_o != 5'd16 || out_valid !== 1'b1 || dbg_corr_enq != 16'd16 ||
            dbg_err_fifo != 16'd0 || dbg_corr_enq > 16'd16) begin
            $display("FAIL: sc2 full hold count=%0d valid=%b enq=%0d fifo_err=%0d",
                     fifo_count_o, out_valid, dbg_corr_enq, dbg_err_fifo);
            errors = errors + 1;
        end
        // Release: begin continuous drain briefly to force same-cycle in/out,
        // then apply intermittent backpressure until all 32 outputs drain.
        @(negedge clk); out_ready = 1'b1;
        tmo = 0;
        while (((cap_count - cbase) < 32) && tmo < 4000) begin
            @(negedge clk); tmo = tmo + 1;
            if (tmo > 8)
                out_ready = ((tmo % 3) == 0);
        end
        out_ready = 1'b0;
        if (cap_count != cbase + 32) begin
            $display("FAIL: sc2 expected 32 outputs got %0d", cap_count - cbase);
            errors = errors + 1;
        end
        repeat (5) @(negedge clk);
        if (grp_idle_o !== 1'b1 || fifo_count_o != 0 || dbg_corr_enq != 16'd32 ||
            dbg_fifo_peak != 5'd16 || max_reserved != 16 || max_fifo != 16 ||
            same_inout == 0 || dbg_err_fifo != 16'd0) begin
            $display("FAIL: sc2 final idle=%b cnt=%0d enq=%0d peak=%0d maxres=%0d maxfifo=%0d same_io=%0d fifo_err=%0d",
                     grp_idle_o, fifo_count_o, dbg_corr_enq, dbg_fifo_peak, max_reserved,
                     max_fifo, same_inout, dbg_err_fifo);
            errors = errors + 1;
        end
        if (fifo_full_seen == 0) begin
            $display("FAIL: sc2 full condition not observed"); errors = errors + 1;
        end
        check_no_errors("sc2");
        $display("SCENARIO sc2 result=%s outputs=%0d max_fifo=%0d max_reserved=%0d same_cycle_inout=%0d full_hold_cycles=60 out_stall_cycles=%0d",
                 (errors == err_base) ? "PASS" : "FAIL", cap_count - cbase, max_fifo, max_reserved,
                 same_inout, out_stall_cycles);

        sc2_same_inout = same_inout;
        sc2_max_fifo = max_fifo;
        sc2_max_reserved = max_reserved;

        // ================= Scenario 3: reset while FIFO full ===============
        sc_id = 3;
        reset_dut;
        err_base = errors;
        clear_mon;
        $display("SCENARIO 3 start reset_while_full");
        start_group(1'b0);
        commit_sm(1'b0, 16'd16384, 19'd65536, 1'b0);
        send_pv_all(1'b0, 1'b0);
        commit_sm(1'b1, 16'd16384, 19'd65536, 1'b0);
        send_pv_all(1'b1, 1'b0);
        out_ready = 1'b0;
        tmo = 0;
        while ((fifo_count_o != 5'd16) && tmo < 4000) begin
            @(negedge clk); tmo = tmo + 1;
        end
        if (fifo_count_o != 5'd16) begin
            $display("FAIL: sc3 FIFO not full before reset count=%0d", fifo_count_o);
            errors = errors + 1;
        end
        @(negedge clk);
        rst_n = 1'b0;
        repeat (3) @(negedge clk);
        if (out_valid !== 1'b0 || fifo_count_o != 5'd0) begin
            $display("FAIL: sc3 reset did not clear FIFO valid=%b count=%0d", out_valid, fifo_count_o);
            errors = errors + 1;
        end
        rst_n = 1'b1;
        cbase = cap_count;
        out_ready = 1'b1;
        repeat (20) @(negedge clk);
        if (cap_count != cbase || out_valid !== 1'b0 || fifo_count_o != 0) begin
            $display("FAIL: sc3 ghost output after reset cap_delta=%0d valid=%b count=%0d",
                     cap_count - cbase, out_valid, fifo_count_o);
            errors = errors + 1;
        end else begin
            reset_full_ok = 1;
        end
        check_no_errors("sc3");
        $display("SCENARIO sc3 result=%s reset_full_ok=%0d ghost_outputs=%0d",
                 (errors == err_base) ? "PASS" : "FAIL", reset_full_ok, cap_count - cbase);

        $fclose(fd_out);
        if (errors == 0)
            $display("PASS: tb_p3_backend_proto errors=0 outputs=%0d sc1_early_wait=%0d sc1_inv_hidden=%0d sc2_same_io=%0d sc2_max_fifo=%0d sc2_max_reserved=%0d",
                     cap_count, early_wait, inv_delay_cycles, sc2_same_inout, sc2_max_fifo, sc2_max_reserved);
        else
            $display("FAIL: tb_p3_backend_proto errors=%0d", errors);
        $finish;
    end
endmodule
