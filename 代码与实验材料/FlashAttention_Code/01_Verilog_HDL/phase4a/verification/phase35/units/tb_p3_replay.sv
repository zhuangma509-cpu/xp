`timescale 1ns/1ps

// Backend replay testbench for Phase-3:
//  * 88 Phase-2 chain records (176 query groups) + 2 directed boundary groups.
//  * PV rows are driven at their original relative trace times and held stable
//    whenever pv_ready is low (handshake/backpressure included).
//  * Outputs are written through the official simple_sram_8port model and read
//    back after every pair of query groups; output timing and SRAM contents are
//    logged for independent checking.
module tb_p3_replay;
    localparam integer ADDR_W = 11;
    localparam integer DATA_W = 16;
    localparam integer SRAM_WORDS = 2048;
    localparam [10:0] OUT_BASE = 11'd1536;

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
    wire [4:0] fifo_count;
    wire norm_done_seen, grp_idle, inv_busy;

    wire [4:0] dbg_fifo_peak;
    wire [31:0] dbg_mul, dbg_byp, dbg_zero;
    wire [31:0] dbg_b0, dbg_b1, dbg_b2, dbg_b3;
    wire [15:0] dbg_hist_writes, dbg_u1_writes, dbg_u_merges, dbg_corr_enq;
    wire [15:0] dbg_eu, dbg_ed, dbg_ec, dbg_ef, dbg_ees, dbg_ehs, dbg_eseq;
    wire [15:0] dbg_inv_tx, dbg_inv_e, dbg_inv_o;
    wire [7:0] dbg_inv_rv;

    p3_backend dut (
        .clk(clk), .rst_n(rst_n),
        .grp_start(grp_start), .grp_qb(grp_qb),
        .sm_valid(sm_valid), .sm_qb(sm_qb), .sm_kb(sm_kb), .sm_row(sm_row),
        .sm_alpha(sm_alpha), .sm_dblock(sm_dblock),
        .pv_valid(pv_valid), .pv_ready(pv_ready), .pv_qb(pv_qb), .pv_kb(pv_kb),
        .pv_f(pv_f), .pv_row(pv_row), .pv_data(pv_data),
        .out_valid(out_valid), .out_ready(out_ready), .out_qb(out_qb),
        .out_f(out_f), .out_row(out_row), .out_o(out_o), .fifo_count_o(fifo_count),
        .norm_done_seen_o(norm_done_seen), .grp_idle_o(grp_idle), .inv_busy_o(inv_busy),
        .dbg_fifo_peak(dbg_fifo_peak),
        .dbg_vpu_mul_lanes(dbg_mul), .dbg_vpu_bypass_lanes(dbg_byp), .dbg_vpu_zero_lanes(dbg_zero),
        .dbg_vpu_beats_mode0(dbg_b0), .dbg_vpu_beats_mode1(dbg_b1),
        .dbg_vpu_beats_mode2(dbg_b2), .dbg_vpu_beats_mode3(dbg_b3),
        .dbg_hist_writes(dbg_hist_writes), .dbg_u1_writes(dbg_u1_writes),
        .dbg_u_merges(dbg_u_merges), .dbg_corr_enq(dbg_corr_enq),
        .dbg_err_u_overflow(dbg_eu), .dbg_err_d_range(dbg_ed),
        .dbg_err_u_collision(dbg_ec), .dbg_err_fifo(dbg_ef),
        .dbg_err_est_stale(dbg_ees), .dbg_err_hist_stale(dbg_ehs),
        .dbg_err_seq(dbg_eseq),
        .dbg_inv_tx_count(dbg_inv_tx), .dbg_inv_even_out(dbg_inv_e),
        .dbg_inv_odd_out(dbg_inv_o), .dbg_inv_r_valid(dbg_inv_rv),
        .ev_d_valid(), .ev_d_qb(), .ev_d_data(),
        .ev_inv_valid(), .ev_inv_qb(), .ev_inv_r(),
        .ev_merge_valid(), .ev_merge_qb(), .ev_merge_f(), .ev_merge_row(), .ev_merge_u(),
        .ev_corr_valid(), .ev_corr_qb(), .ev_corr_f(), .ev_corr_row(),
        .ev_corr_q0(), .ev_corr_r0(), .ev_corr_fixup(), .ev_corr_q(),
        .ev_corr_r(), .ev_corr_y(), .ev_corr_sat(), .ev_corr_o(), .ev_corr_err()
    );

    // External SRAM bus: DUT owns writes on output handshake; TB owns readback.
    reg tb_owns_sram;
    reg tb_wr_mode;
    reg [7:0] tb_en;
    reg [87:0] tb_addr;
    reg [127:0] tb_wdata;
    wire dut_wr_mode = out_valid && out_ready;
    wire [7:0] dut_en = 8'hff;
    wire [87:0] dut_addr;
    wire [127:0] dut_wdata = out_o;
    genvar gl;
    generate
        for (gl = 0; gl < 8; gl = gl + 1) begin : addrs
            assign dut_addr[gl*ADDR_W +: ADDR_W] =
                OUT_BASE + (out_qb ? 11'd256 : 11'd0) +
                ({8'd0, out_row} * 11'd32) + ({9'd0, out_f} * 11'd8) + gl;
        end
    endgenerate
    wire bus_wr_mode = tb_owns_sram ? tb_wr_mode : dut_wr_mode;
    wire [7:0] bus_en = tb_owns_sram ? tb_en : (dut_wr_mode ? dut_en : 8'd0);
    wire [87:0] bus_addr = tb_owns_sram ? tb_addr : dut_addr;
    wire [127:0] bus_wdata = tb_owns_sram ? tb_wdata : dut_wdata;
    wire [127:0] sram_rdata;
    simple_sram_8port #(.DATA_W(DATA_W), .ADDR_W(ADDR_W), .DEPTH(SRAM_WORDS)) external_sram (
        .clk(clk), .wr_mode(bus_wr_mode), .en(bus_en), .addr(bus_addr),
        .wdata(bus_wdata), .rdata(sram_rdata)
    );

    integer fd_stim, fd_pv, fd_out, fd_back, fd_grp;
    integer gi, idx, kt, n, i, t, j, b, lane;
    integer ev[0:63];
    reg [279:0] payload[0:63];
    reg [151:0] d1_vec, d2_vec;
    reg [127:0] alpha_vec;
    integer ev0, ev_rel[0:63];
    integer n_pv, n_out, fail, groups_done;
    integer pv_stall_cur, pv_stall_total, out_stall_total;
    integer t_loop;
    integer expected_qb;
    integer seen_out;
    integer beat;
    integer seed_seen;
    integer c_hist0, c_u10, c_merge0, c_corr0, c_invtx0;
    integer err0;
    integer first_pv_accept, last_pv_accept, first_out, last_out;
    integer out_dup, out_wrong_qb;
    integer inv_tx_delta, hist_delta, u1_delta, merge_delta, corr_delta, err_delta;
    reg [295:0] pv_data_packed;
    reg pv_fire, out_fire, stall_pv, stall_out;
    integer total_pv, total_out, total_back_beats;

    task drive_idle;
        begin
            grp_start = 0; sm_valid = 0; pv_valid = 0; out_ready = 0;
            sm_qb = 0; sm_kb = 0; sm_row = 0; sm_alpha = 0; sm_dblock = 0;
            pv_qb = 0; pv_kb = 0; pv_f = 0; pv_row = 0; pv_data = 0;
        end
    endtask

    function integer err_sum;
        input dummy;
        begin
            err_sum = dbg_eu + dbg_ed + dbg_ec + dbg_ef + dbg_ees + dbg_ehs + dbg_eseq;
        end
    endfunction

    initial begin
        clk = 0; rst_n = 0;
        tb_owns_sram = 0; tb_wr_mode = 0; tb_en = 0; tb_addr = 0; tb_wdata = 0;
        drive_idle;
        fail = 0; groups_done = 0; total_pv = 0; total_out = 0; total_back_beats = 0;
        fd_stim = $fopen("build/replay_stim.txt", "r");
        if (fd_stim == 0) begin
            $display("REPLAY_FAIL cannot open build/replay_stim.txt");
            $finish;
        end
        fd_pv = $fopen("build/replay_pv.log", "w");
        fd_out = $fopen("build/replay_out.log", "w");
        fd_back = $fopen("build/replay_back.log", "w");
        fd_grp = $fopen("build/replay_grp.log", "w");
        if (fd_pv == 0 || fd_out == 0 || fd_back == 0 || fd_grp == 0) begin
            $display("REPLAY_FAIL cannot open log files");
            $finish;
        end

        repeat (4) @(negedge clk);
        rst_n = 1;
        @(negedge clk);

        for (gi = 0; gi < 178; gi = gi + 1) begin
            if ($fscanf(fd_stim, "%d %d %h %h %h", idx, kt, d1_vec, d2_vec, alpha_vec) != 5) begin
                $display("REPLAY_FAIL short stimulus at group %0d", gi);
                fail = fail + 1;
                gi = 178;
            end else begin
                for (i = 0; i < 64; i = i + 1) begin
                    if ($fscanf(fd_stim, "%d %h", ev[i], payload[i]) != 2) begin
                        $display("REPLAY_FAIL short payload group %0d event %0d", gi, i);
                        fail = fail + 1;
                        ev[i] = 0; payload[i] = 0;
                    end
                end
                if (idx != gi) begin
                    $display("REPLAY_FAIL index mismatch got %0d expected %0d", idx, gi);
                    fail = fail + 1;
                end
                expected_qb = gi % 2;
                ev0 = ev[0];
                for (i = 0; i < 64; i = i + 1)
                    ev_rel[i] = ev[i] - ev0;

                // Snapshot cumulative backend telemetry before the group.
                c_hist0 = dbg_hist_writes; c_u10 = dbg_u1_writes;
                c_merge0 = dbg_u_merges; c_corr0 = dbg_corr_enq;
                c_invtx0 = dbg_inv_tx; err0 = err_sum(0);

                tb_owns_sram = 0; tb_wr_mode = 0; tb_en = 0;
                // Pulse grp_start (one cycle).
                grp_start = 1; grp_qb = expected_qb[0];
                sm_valid = 0; pv_valid = 0; out_ready = 0;
                @(posedge clk); @(negedge clk);
                grp_start = 0;

                n_pv = 0; n_out = 0; seen_out = 0;
                pv_stall_cur = 0; pv_stall_total = 0; out_stall_total = 0;
                first_pv_accept = -1; last_pv_accept = -1;
                first_out = -1; last_out = -1;
                out_dup = 0; out_wrong_qb = 0;

                // Local t=0 starts here. Softmax commits occupy t=0..15; PV events
                // are shifted by +30 preserving all original relative gaps.
                t = 0;
                while (t < 6000 && !(n_pv == 64 && n_out == 32 && grp_idle === 1'b1)) begin
                    // Softmax commit schedule.
                    sm_valid = 0; sm_kb = 0; sm_row = 0; sm_alpha = 0; sm_dblock = 0;
                    if (t >= 0 && t < 8) begin
                        sm_valid = 1; sm_kb = 0; sm_row = t[2:0];
                        sm_dblock = d1_vec[t*19 +: 19];
                    end else if (t >= 8 && t < 16) begin
                        sm_valid = 1; sm_kb = 1; sm_row = (t - 8);
                        sm_dblock = d2_vec[(t-8)*19 +: 19];
                        sm_alpha = alpha_vec[(t-8)*16 +: 16];
                    end
                    sm_qb = expected_qb[0];

                    // PV driver: hold current event stable until accepted.
                    pv_valid = 0; pv_kb = 0; pv_f = 0; pv_row = 0; pv_data = 0; pv_qb = expected_qb[0];
                    if (n_pv < 64 && t >= (30 + ev_rel[n_pv])) begin
                        pv_valid = 1;
                        pv_kb = (n_pv >= 32);
                        pv_f = (n_pv / 8) % 4;
                        pv_row = n_pv % 8;
                        pv_data_packed = 0;
                        for (j = 0; j < 8; j = j + 1)
                            pv_data_packed[j*37 +: 35] = payload[n_pv][j*35 +: 35];
                        pv_data = pv_data_packed;
                    end

                    // Deterministic output backpressure pattern (20% stalled).
                    out_ready = ((t % 5) != 0);

                    #1;
                    pv_fire = pv_valid && pv_ready;
                    out_fire = out_valid && out_ready;
                    stall_pv = pv_valid && !pv_ready;
                    stall_out = out_valid && !out_ready;

                    if (stall_pv) begin
                        pv_stall_cur = pv_stall_cur + 1;
                        pv_stall_total = pv_stall_total + 1;
                    end
                    if (stall_out)
                        out_stall_total = out_stall_total + 1;

                    if (pv_fire) begin
                        $fdisplay(fd_pv, "PVG %0d %0d %0d %0d %0d %0d",
                                  gi, n_pv, ev[n_pv], ev_rel[n_pv], t, pv_stall_cur);
                        if (first_pv_accept < 0) first_pv_accept = t;
                        last_pv_accept = t;
                        pv_stall_cur = 0;
                        n_pv = n_pv + 1;
                        total_pv = total_pv + 1;
                    end
                    if (out_fire) begin
                        beat = out_row * 4 + out_f;
                        if ((seen_out >> beat) & 1)
                            out_dup = out_dup + 1;
                        seen_out = seen_out | (1 << beat);
                        if (out_qb !== expected_qb[0])
                            out_wrong_qb = out_wrong_qb + 1;
                        $fdisplay(fd_out, "OUT %0d %0d %0d %0d %0d %032h",
                                  gi, t, out_qb, out_row, out_f, out_o);
                        if (first_out < 0) first_out = t;
                        last_out = t;
                        n_out = n_out + 1;
                        total_out = total_out + 1;
                    end

                    @(posedge clk);
                    @(negedge clk);
                    t = t + 1;
                end
                sm_valid = 0; pv_valid = 0; out_ready = 0;

                hist_delta = dbg_hist_writes - c_hist0;
                u1_delta = dbg_u1_writes - c_u10;
                merge_delta = dbg_u_merges - c_merge0;
                corr_delta = dbg_corr_enq - c_corr0;
                inv_tx_delta = dbg_inv_tx - c_invtx0;
                err_delta = err_sum(0) - err0;

                $fdisplay(fd_grp, "GRP %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                          gi, expected_qb, t, n_pv, n_out, first_pv_accept, last_pv_accept,
                          first_out, last_out, pv_stall_total, out_stall_total,
                          hist_delta, u1_delta, merge_delta, corr_delta, inv_tx_delta);
                if (err_delta != 0 || hist_delta != 32 || u1_delta != 32 ||
                    merge_delta != 32 || corr_delta != 32 || inv_tx_delta != 1 ||
                    n_pv != 64 || n_out != 32 || seen_out != 32'hffffffff ||
                    out_dup != 0 || out_wrong_qb != 0 || t >= 6000) begin
                    $display("REPLAY_FAIL group=%0d t=%0d pv=%0d out=%0d seen=%08x dup=%0d wrong_qb=%0d err_delta=%0d hist=%0d u1=%0d mg=%0d corr=%0d invtx=%0d fifo=%0d",
                             gi, t, n_pv, n_out, seen_out, out_dup, out_wrong_qb, err_delta,
                             hist_delta, u1_delta, merge_delta, corr_delta, inv_tx_delta, fifo_count);
                    fail = fail + 1;
                end

                // Read back both query-block halves after the odd (qb=1) group.
                if (expected_qb == 1) begin
                    drive_idle;
                    @(negedge clk);
                    tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 8'hff;
                    for (b = 0; b < 64; b = b + 1) begin
                        for (lane = 0; lane < 8; lane = lane + 1)
                            tb_addr[lane*ADDR_W +: ADDR_W] = OUT_BASE + b*8 + lane;
                        #1;
                        $fdisplay(fd_back, "BACK %0d %0d %032h", gi/2, b, sram_rdata);
                        total_back_beats = total_back_beats + 1;
                    end
                    tb_en = 8'd0; tb_owns_sram = 0;
                    @(negedge clk);
                end
                groups_done = groups_done + 1;
            end
        end

        if (err_sum(0) != 0) begin
            $display("REPLAY_FAIL final backend errors u_ov=%0d d=%0d coll=%0d fifo=%0d est=%0d hist=%0d seq=%0d",
                     dbg_eu, dbg_ed, dbg_ec, dbg_ef, dbg_ees, dbg_ehs, dbg_eseq);
            fail = fail + 1;
        end
        $fclose(fd_stim); $fclose(fd_pv); $fclose(fd_out); $fclose(fd_back); $fclose(fd_grp);
        if (fail == 0 && groups_done == 178 && total_pv == 178*64 && total_out == 178*32 && total_back_beats == 89*64)
            $display("REPLAY_PASS groups=%0d pv=%0d out=%0d back_beats=%0d", groups_done, total_pv, total_out, total_back_beats);
        else
            $display("REPLAY_FAIL groups=%0d pv=%0d out=%0d back_beats=%0d fail_count=%0d", groups_done, total_pv, total_out, total_back_beats, fail);
        $finish;
    end
endmodule
