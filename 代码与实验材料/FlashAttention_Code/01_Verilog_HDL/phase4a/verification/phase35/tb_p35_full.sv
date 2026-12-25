`timescale 1ns/1ps

// Parameterised full-machine self-checking testbench.
// Reads build/q.mem, build/k.mem, build/v.mem and build/expected.mem.
// Runtime plusargs:
//   +STRESS=1   enable stress profile inside the core
//   +TRACE=1    write intermediate event trace to build/trace.txt
//   +CYCLES=1   write per-cycle CSV to build/cycles.csv
//   +BUS=1      write external SRAM bus trace to build/bus_trace.csv
// Always writes build/rtl_output.mem and build/summary.txt.
module tb_p3_full_base #(
    parameter EXP_MODE = 0,
    parameter ENABLE_PREFETCH = 1,
    parameter ENABLE_CROSS_Q = 1,
    parameter STRESS_DEFAULT = 0
);
    localparam integer LANES = 8;
    localparam integer ADDR_W = 11;
    localparam integer DATA_W = 16;
    localparam integer MATRIX_WORDS = 512;
    localparam integer SRAM_WORDS = 2048;
    localparam integer MAX_CYCLES = 100000;
    localparam [ADDR_W-1:0] Q_BASE = 11'd0;
    localparam [ADDR_W-1:0] K_BASE = 11'd512;
    localparam [ADDR_W-1:0] V_BASE = 11'd1024;
    localparam [ADDR_W-1:0] OUT_BASE = 11'd1536;

    reg clk, rst_n, start;
    wire busy, done;
    reg stress_en;
    wire sram_wr_mode;
    wire [LANES-1:0] sram_en;
    wire [LANES*ADDR_W-1:0] sram_addr;
    wire [LANES*DATA_W-1:0] sram_wdata;
    wire [LANES*DATA_W-1:0] sram_rdata;

    reg tb_owns_sram;
    reg tb_wr_mode;
    reg [LANES-1:0] tb_en;
    reg [LANES*ADDR_W-1:0] tb_addr;
    reg [LANES*DATA_W-1:0] tb_wdata;
    wire bus_wr_mode = tb_owns_sram ? tb_wr_mode : sram_wr_mode;
    wire [LANES-1:0] bus_en = tb_owns_sram ? tb_en : sram_en;
    wire [LANES*ADDR_W-1:0] bus_addr = tb_owns_sram ? tb_addr : sram_addr;
    wire [LANES*DATA_W-1:0] bus_wdata = tb_owns_sram ? tb_wdata : sram_wdata;

    flash_attention_core #(
        .EXP_MODE(EXP_MODE),
        .ENABLE_PREFETCH(ENABLE_PREFETCH),
        .ENABLE_CROSS_Q(ENABLE_CROSS_Q)
    ) dut (
        .clk(clk), .rst_n(rst_n), .start(start), .busy(busy), .done(done),
        .q_base_addr(Q_BASE), .k_base_addr(K_BASE), .v_base_addr(V_BASE),
        .out_base_addr(OUT_BASE),
        .sram_wr_mode(sram_wr_mode), .sram_en(sram_en),
        .sram_addr(sram_addr), .sram_wdata(sram_wdata), .sram_rdata(sram_rdata),
        .stress_en(stress_en),
        .dbg_cycles(), .dbg_done_cycle(), .dbg_first_write_cycle(),
        .dbg_last_write_cycle(), .dbg_read_q(), .dbg_read_k(), .dbg_read_v(),
        .dbg_writes(), .dbg_unique_words(), .dbg_mac(),
        .dbg_writes_qb0(), .dbg_writes_qb1(),
        .dbg_arb_conflict_cycles(), .dbg_arb_max_read_block(),
        .dbg_first_conflict_cycle(), .dbg_bank_wait_cycles(),
        .dbg_write_bp_cycles(), .dbg_prefetch_overlap_cycles(), .dbg_wait_cycles(),
        .dbg_stress_row_bp_hits(), .dbg_stress_row_bp_cycles(),
        .dbg_stress_pause_hits(), .dbg_stress_pause_cycles(),
        .dbg_stress_sm_stall_hits(), .dbg_stress_sm_stall_cycles(),
        .dbg_stress_k1_delay_hit(), .dbg_stress_k1_delay_cycles(),
        .dbg_stress_write_hold_hit(), .dbg_stress_write_hold_cycles(),
        .dbg_stress_cross_delay_hit(), .dbg_stress_cross_delay_cycles(),
        .dbg_err_core(), .dbg_err_load(), .dbg_err_pc(),
        .dbg_loader_err_count(), .dbg_pc_err_count(),
        .dbg_fifo_peak(), .dbg_vpu_mul_lanes(), .dbg_vpu_bypass_lanes(),
        .dbg_vpu_zero_lanes(), .dbg_vpu_beats_mode0(), .dbg_vpu_beats_mode1(),
        .dbg_vpu_beats_mode2(), .dbg_vpu_beats_mode3(),
        .dbg_hist_writes(), .dbg_u1_writes(), .dbg_u_merges(), .dbg_corr_enq(),
        .dbg_err_u_overflow(), .dbg_err_d_range(), .dbg_err_u_collision(),
        .dbg_err_fifo(), .dbg_err_est_stale(), .dbg_err_hist_stale(),
        .dbg_err_seq(), .dbg_inv_tx_count(), .dbg_inv_even_out(),
        .dbg_inv_odd_out(), .dbg_inv_r_valid(),
        .ev_qk_valid(), .ev_qk_qb(), .ev_qk_kb(), .ev_qk_row(), .ev_qk_data(),
        .ev_sm_valid(), .ev_sm_qb(), .ev_sm_kb(), .ev_sm_row(),
        .ev_sm_m0(), .ev_sm_mfinal(), .ev_sm_alpha(), .ev_sm_bypass(),
        .ev_sm_dblock(), .ev_sm_p(),
        .ev_pv_valid(), .ev_pv_qb(), .ev_pv_kb(), .ev_pv_f(),
        .ev_pv_row(), .ev_pv_data(),
        .ev_d_valid(), .ev_d_qb(), .ev_d_data(),
        .ev_inv_valid(), .ev_inv_qb(), .ev_inv_r(),
        .ev_merge_valid(), .ev_merge_qb(), .ev_merge_f(), .ev_merge_row(),
        .ev_merge_u(),
        .ev_corr_valid(), .ev_corr_qb(), .ev_corr_f(), .ev_corr_row(),
        .ev_corr_q0(), .ev_corr_r0(), .ev_corr_fixup(), .ev_corr_q(),
        .ev_corr_r(), .ev_corr_y(), .ev_corr_sat(), .ev_corr_o(), .ev_corr_err()
    );

`ifdef P35_BLOCK_SM
    wire tb_sm_start = dut.sm_start;
    wire tb_sm_ready = dut.sm_ready;
`else
    wire tb_sm_start = dut.sm_in_valid;
    wire tb_sm_ready = dut.sm_in_ready;
`endif

    simple_sram_8port #(.DATA_W(DATA_W), .ADDR_W(ADDR_W), .DEPTH(SRAM_WORDS)) external_sram (
        .clk(clk), .wr_mode(bus_wr_mode), .en(bus_en), .addr(bus_addr),
        .wdata(bus_wdata), .rdata(sram_rdata)
    );

    always #5 clk = ~clk;

    // Optional narrow window VCD dump (write cycles inclusive, core cycle numbering).
    initial begin : vcd_window
        integer vcd_start_arg, vcd_end_arg;
        vcd_start_arg = -1;
        vcd_end_arg = -1;
        if ($value$plusargs("VCD_START=%d", vcd_start_arg)) ;
        if ($value$plusargs("VCD_END=%d", vcd_end_arg)) ;
        if ((vcd_start_arg >= 0) && (vcd_end_arg >= vcd_start_arg)) begin
            $dumpfile("build/window.vcd");
            wait (dut_active && (tb_cycle >= vcd_start_arg));
            $dumpvars(1, tb_p3_full_base);
            $dumpvars(0, dut);
            wait (!dut_active || (tb_cycle > vcd_end_arg));
            $dumpoff;
        end
    end

    reg [DATA_W-1:0] stimulus [0:OUT_BASE-1];
    reg [DATA_W-1:0] expected [0:MATRIX_WORDS-1];

    integer stress_arg, trace_arg, cycles_arg, bus_arg;
    integer fd_trace, fd_cycles, fd_bus;
    integer tb_cycle;
    integer dut_active;
    integer done_seen_cycle;
    reg cycles_stop;

    integer bus_read_q, bus_read_k, bus_read_v;
    integer bus_write_beats, bus_unique_words, bus_dup, bus_bad_addr;
    integer bus_bad_lane_en, bus_bad_region, bus_post_done_wr;
    integer bus_protocol_errors;
    reg [511:0] bus_seen;
    integer lo, li, second;
    reg [10:0] lane_a;
    reg [10:0] lane_a2;
    integer region;
    integer uniq_add;
    reg busy_ignored_start_check;

    // ------------------------------------------------------------------
    // Bus monitor / cycle logger.
    // ------------------------------------------------------------------
    always @(posedge clk) begin
        if (rst_n && !tb_owns_sram) tb_cycle <= tb_cycle + 1;
        if (cycles_arg != 0 && !tb_owns_sram && dut_active && (dut.state == 5'd20))
            cycles_stop <= 1'b1;

        if (rst_n && !tb_owns_sram && dut_active) begin
            if (sram_wr_mode) begin
                if (done === 1'b1) bus_post_done_wr <= bus_post_done_wr + 1;
                if (sram_en !== 8'hff) bus_bad_lane_en <= bus_bad_lane_en + 1;
                uniq_add = 0;
                for (lo = 0; lo < 8; lo = lo + 1) begin
                    lane_a = sram_addr[lo*11 +: 11];
                    if ((^lane_a === 1'bx) || (lane_a < OUT_BASE) || (lane_a >= SRAM_WORDS)) begin
                        bus_bad_addr <= bus_bad_addr + 1;
                        bus_protocol_errors <= bus_protocol_errors + 1;
                    end else if (sram_en[lo]) begin
                        if (bus_seen[lane_a - OUT_BASE]) begin
                            bus_dup <= bus_dup + 1;
                            bus_protocol_errors <= bus_protocol_errors + 1;
                        end else begin
                            bus_seen[lane_a - OUT_BASE] <= 1'b1;
                            uniq_add = uniq_add + 1;
                        end
                    end
                    for (second = lo + 1; second < 8; second = second + 1) begin
                        if (sram_en[lo] && sram_en[second] &&
                            (sram_addr[lo*11 +: 11] == sram_addr[second*11 +: 11])) begin
                            bus_dup <= bus_dup + 1;
                            bus_protocol_errors <= bus_protocol_errors + 1;
                        end
                    end
                end
                bus_write_beats <= bus_write_beats + 1;
                bus_unique_words <= bus_unique_words + uniq_add;
            end else if (sram_en != 8'd0) begin
                // Read beat from loader.
                if (sram_en !== 8'hff) begin
                    bus_bad_lane_en <= bus_bad_lane_en + 1;
                    bus_protocol_errors <= bus_protocol_errors + 1;
                end
                lane_a = sram_addr[0 +: 11];
                if (lane_a < K_BASE) region = 0;
                else if (lane_a < V_BASE) region = 1;
                else if (lane_a < OUT_BASE) region = 2;
                else region = 3;
                if (region == 3) begin
                    bus_bad_region <= bus_bad_region + 1;
                    bus_protocol_errors <= bus_protocol_errors + 1;
                end else begin
                    if (region == 0) bus_read_q <= bus_read_q + 1;
                    else if (region == 1) bus_read_k <= bus_read_k + 1;
                    else bus_read_v <= bus_read_v + 1;
                end
                for (lo = 1; lo < 8; lo = lo + 1) begin
                    lane_a2 = sram_addr[lo*11 +: 11];
                    if (region == 0 && lane_a2 >= K_BASE) bus_bad_region <= bus_bad_region + 1;
                    if (region == 1 && (lane_a2 < K_BASE || lane_a2 >= V_BASE)) bus_bad_region <= bus_bad_region + 1;
                    if (region == 2 && (lane_a2 < V_BASE || lane_a2 >= OUT_BASE)) bus_bad_region <= bus_bad_region + 1;
                end
                // all 8 read lanes should be distinct
                for (lo = 0; lo < 8; lo = lo + 1)
                    for (second = lo + 1; second < 8; second = second + 1)
                        if (sram_addr[lo*11 +: 11] == sram_addr[second*11 +: 11]) begin
                            bus_protocol_errors <= bus_protocol_errors + 1;
                        end
            end
        end

        if (cycles_arg != 0 && !tb_owns_sram && dut_active && !cycles_stop && (done !== 1'b1) && fd_cycles != 0) begin
            $fwrite(fd_cycles, "%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d\n",
                tb_cycle + 1, dut.state, dut.qb_cur, dut.kb_cur, dut.pv_f,
                dut.array_busy, dut.array_in_valid, dut.array_in_ready,
                dut.array_row_valid, dut.array_row_ready,
                dut.loader_loading, dut.loader_ext_en,
                dut.loader_beat_r, dut.loader_load_kind_r, dut.loader_load_blk_r,
                dut.wr_grant, dut.sram_wr_mode,
                dut.backend_out_valid ? dut.backend_out_qb : 1'b0,
                dut.backend_out_valid ? dut.backend_out_f : 2'd0,
                dut.backend_out_valid ? dut.backend_out_row : 3'd0,
                (dut.wr_grant || (dut.loader_ext_en != 8'd0)) ? dut.sram_addr[10:0] : 11'd0,
                dut.backend_fifo_count, dut.u_backend.reserved, dut.u_backend.corr_inflight,
                dut.backend_out_valid, dut.backend_out_ready,
                tb_sm_start, tb_sm_ready, dut.sm_out_valid, dut.sm_out_ready,
                dut.u_backend.vpu_in_valid, dut.u_backend.vpu_in_ready,
                dut.u_backend.vpu_out_valid, dut.u_backend.vpu_out_mode,
                dut.array_pause, dut.stress_row_hold, dut.stress_sm_hold, dut.stress_wh_block,
                dut.err_core, dut.err_load, dut.err_pc,
                dut.be_err_u_ov, dut.be_err_d_range, dut.be_err_u_coll,
                dut.be_err_fifo, dut.be_err_est, dut.be_err_hist, dut.be_err_seq,
                dut.ev_qk_valid, dut.ev_sm_valid, dut.ev_pv_valid,
                dut.ev_d_valid, dut.ev_inv_valid, dut.ev_merge_valid, dut.ev_corr_valid);
        end
    end

    always @(posedge clk) begin
        if (fd_bus != 0 && !tb_owns_sram && dut_active && !cycles_stop && (done !== 1'b1))
            $fwrite(fd_bus, "%0d,%0d,%02x,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%04x,%04x,%04x,%04x,%04x,%04x,%04x,%04x\n",
                tb_cycle + 1, sram_wr_mode, sram_en,
                sram_addr[0*11 +: 11], sram_addr[1*11 +: 11], sram_addr[2*11 +: 11], sram_addr[3*11 +: 11],
                sram_addr[4*11 +: 11], sram_addr[5*11 +: 11], sram_addr[6*11 +: 11], sram_addr[7*11 +: 11],
                sram_wdata[0*16 +: 16], sram_wdata[1*16 +: 16], sram_wdata[2*16 +: 16], sram_wdata[3*16 +: 16],
                sram_wdata[4*16 +: 16], sram_wdata[5*16 +: 16], sram_wdata[6*16 +: 16], sram_wdata[7*16 +: 16]);
    end

    // ------------------------------------------------------------------
    // Intermediate event trace.
    // ------------------------------------------------------------------
    integer k;
    always @(posedge clk) begin
        if (fd_trace != 0) begin
            if (dut.ev_qk_valid) begin
                $fwrite(fd_trace, "QK %0d %0d %0d %0d", tb_cycle, dut.ev_qk_qb, dut.ev_qk_kb, dut.ev_qk_row);
                for (k = 0; k < 8; k = k + 1)
                    $fwrite(fd_trace, " %09x", dut.ev_qk_data[k*37 +: 37]);
                $fwrite(fd_trace, "\n");
            end
            if (dut.ev_sm_valid) begin
                $fwrite(fd_trace, "SM %0d %0d %0d %0d %010x %010x %04x %0d %05x",
                    tb_cycle, dut.ev_sm_qb, dut.ev_sm_kb, dut.ev_sm_row,
                    dut.ev_sm_m0, dut.ev_sm_mfinal, dut.ev_sm_alpha,
                    dut.ev_sm_bypass, dut.ev_sm_dblock);
                for (k = 0; k < 8; k = k + 1)
                    $fwrite(fd_trace, " %04x", dut.ev_sm_p[k*16 +: 16]);
                $fwrite(fd_trace, "\n");
            end
            if (dut.ev_pv_valid) begin
                $fwrite(fd_trace, "PV %0d %0d %0d %0d %0d",
                    tb_cycle, dut.ev_pv_qb, dut.ev_pv_kb, dut.ev_pv_f, dut.ev_pv_row);
                for (k = 0; k < 8; k = k + 1)
                    $fwrite(fd_trace, " %09x", dut.ev_pv_data[k*37 +: 37]);
                $fwrite(fd_trace, "\n");
            end
            if (dut.ev_d_valid) begin
                $fwrite(fd_trace, "D %0d %0d", tb_cycle, dut.ev_d_qb);
                for (k = 0; k < 8; k = k + 1)
                    $fwrite(fd_trace, " %06x", dut.ev_d_data[k*21 +: 21]);
                $fwrite(fd_trace, "\n");
            end
            if (dut.ev_inv_valid) begin
                $fwrite(fd_trace, "INV %0d %0d", tb_cycle, dut.ev_inv_qb);
                for (k = 0; k < 8; k = k + 1)
                    $fwrite(fd_trace, " %06x", dut.ev_inv_r[k*21 +: 21]);
                $fwrite(fd_trace, "\n");
            end
            if (dut.ev_merge_valid) begin
                $fwrite(fd_trace, "MG %0d %0d %0d %0d",
                    tb_cycle, dut.ev_merge_qb, dut.ev_merge_f, dut.ev_merge_row);
                for (k = 0; k < 8; k = k + 1)
                    $fwrite(fd_trace, " %09x", dut.ev_merge_u[k*35 +: 35]);
                $fwrite(fd_trace, "\n");
            end
            if (dut.ev_corr_valid) begin
                $fwrite(fd_trace, "CORR %0d %0d %0d %0d",
                    tb_cycle, dut.ev_corr_qb, dut.ev_corr_f, dut.ev_corr_row);
                for (k = 0; k < 8; k = k + 1) begin
                    $fwrite(fd_trace, " %06x", dut.ev_corr_q0[k*21 +: 21]);
                    $fwrite(fd_trace, " %06x", dut.ev_corr_r0[k*22 +: 22]);
                    $fwrite(fd_trace, " %0d", dut.ev_corr_fixup[k]);
                    $fwrite(fd_trace, " %06x", dut.ev_corr_q[k*22 +: 22]);
                    $fwrite(fd_trace, " %06x", dut.ev_corr_r[k*22 +: 22]);
                    $fwrite(fd_trace, " %06x", dut.ev_corr_y[k*22 +: 22]);
                    $fwrite(fd_trace, " %0d", dut.ev_corr_sat[k]);
                    $fwrite(fd_trace, " %04x", dut.ev_corr_o[k*16 +: 16]);
                end
                $fwrite(fd_trace, "\n");
            end
        end
    end

    // ------------------------------------------------------------------
    // Input load / output check helpers.
    // ------------------------------------------------------------------
    task load_inputs;
        integer address, lane;
        begin
            tb_wr_mode = 1'b1;
            tb_en = 8'hff;
            for (address = Q_BASE; address < OUT_BASE; address = address + LANES) begin
                for (lane = 0; lane < LANES; lane = lane + 1) begin
                    tb_addr[lane*ADDR_W +: ADDR_W] = address + lane;
                    tb_wdata[lane*DATA_W +: DATA_W] = stimulus[address + lane];
                end
                @(negedge clk);
            end
            tb_en = 8'd0;
            tb_wr_mode = 1'b0;
        end
    endtask

    integer mismatches;
    integer first_mis_idx;
    integer fd_out;
    reg [DATA_W-1:0] actual;
    task check_output;
        integer idx, lane;
        begin
            mismatches = 0;
            first_mis_idx = -1;
            fd_out = $fopen("build/rtl_output.mem", "w");
            if (fd_out == 0) begin
                $display("FAIL: cannot open build/rtl_output.mem");
                $finish;
            end
            tb_en = 8'hff;
            for (idx = 0; idx < MATRIX_WORDS; idx = idx + LANES) begin
                for (lane = 0; lane < LANES; lane = lane + 1)
                    tb_addr[lane*ADDR_W +: ADDR_W] = OUT_BASE + idx + lane;
                #1;
                for (lane = 0; lane < LANES; lane = lane + 1) begin
                    actual = sram_rdata[lane*DATA_W +: DATA_W];
                    $fdisplay(fd_out, "%04x", actual);
                    if (actual !== expected[idx + lane]) begin
                        if (mismatches < 8)
                            $display("FAIL: O[%0d] expected %04x got %04x",
                                idx + lane, expected[idx + lane], actual);
                        if (first_mis_idx < 0) first_mis_idx = idx + lane;
                        mismatches = mismatches + 1;
                    end
                end
                @(negedge clk);
            end
            tb_en = 8'd0;
            $fclose(fd_out);
        end
    endtask

    integer index;
    integer cycles;
    integer errors_total;
    integer pass;
    integer fd_sum;
    integer fd_in;
    integer val;
    integer errors_dut;
    integer done_ok;
    integer done_post;

    initial begin
        clk = 0; rst_n = 0; start = 0;
        tb_owns_sram = 1; tb_wr_mode = 0; tb_en = 0; tb_addr = 0; tb_wdata = 0;
        stress_en = 0; tb_cycle = 0; dut_active = 0; done_seen_cycle = 0; cycles_stop = 1'b0;

        stress_arg = STRESS_DEFAULT; trace_arg = 0; cycles_arg = 0; bus_arg = 0;
        if ($value$plusargs("STRESS=%d", stress_arg)) ;
        stress_en = (stress_arg != 0);
        if ($value$plusargs("TRACE=%d", trace_arg)) ;
        if ($value$plusargs("CYCLES=%d", cycles_arg)) ;
        if ($value$plusargs("BUS=%d", bus_arg)) ;
        fd_trace = 0; fd_cycles = 0; fd_bus = 0;
        if (bus_arg != 0) begin
            fd_bus = $fopen("build/bus_trace.csv", "w");
            if (fd_bus != 0)
                $fwrite(fd_bus, "cycle,wr_mode,en,addr0,addr1,addr2,addr3,addr4,addr5,addr6,addr7,w0,w1,w2,w3,w4,w5,w6,w7\n");
        end
        if (trace_arg != 0) fd_trace = $fopen("build/trace.txt", "w");
        if (cycles_arg != 0) begin
            fd_cycles = $fopen("build/cycles.csv", "w");
            if (fd_cycles != 0)
                $fwrite(fd_cycles, "cycle,state,qb,kb,pv_f,array_busy,array_in_valid,array_in_ready,array_row_valid,array_row_ready,loader_loading,loader_ext_en,loader_beat,loader_kind,loader_blk,wr_grant,wr_mode,wr_qb,wr_f,wr_row,wr_addr,fifo_count,fifo_reserved,corr_inflight,out_valid,out_ready,sm_start,sm_ready,sm_out_valid,sm_out_ready,vpu_in_valid,vpu_in_ready,vpu_out_valid,vpu_out_mode,array_pause,stress_row_hold,stress_sm_hold,stress_wh_block,err_core,err_load,err_pc,err_u_ov,err_d_range,err_u_coll,err_fifo,err_est,err_hist,err_seq,ev_qk,ev_sm,ev_pv,ev_d,ev_inv,ev_merge,ev_corr\n");
        end

        bus_read_q = 0; bus_read_k = 0; bus_read_v = 0;
        bus_write_beats = 0; bus_unique_words = 0; bus_dup = 0;
        bus_bad_addr = 0; bus_bad_lane_en = 0; bus_bad_region = 0;
        bus_post_done_wr = 0; bus_protocol_errors = 0; bus_seen = 512'd0;

        $readmemh("build/q.mem", stimulus, Q_BASE, K_BASE - 1);
        $readmemh("build/k.mem", stimulus, K_BASE, V_BASE - 1);
        $readmemh("build/v.mem", stimulus, V_BASE, OUT_BASE - 1);
        $readmemh("build/expected.mem", expected);

        for (index = Q_BASE; index < OUT_BASE; index = index + 1) begin
            if ((^stimulus[index]) === 1'bx) begin
                $display("FAIL: missing Q/K/V at %0d", index);
                $finish;
            end
        end
        for (index = 0; index < MATRIX_WORDS; index = index + 1) begin
            if ((^expected[index]) === 1'bx) begin
                $display("FAIL: missing expected at %0d", index);
                $finish;
            end
        end

        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);
        load_inputs;

        tb_owns_sram = 1'b0;
        dut_active = 1'b1;
        tb_cycle = 0;
        start = 1'b1;
        @(negedge clk);
        start = 1'b0;
        cycles = 1;
        while (done !== 1'b1 && cycles < MAX_CYCLES) begin
            @(negedge clk);
            cycles = cycles + 1;
        end

        done_ok = (done === 1'b1) && (busy === 1'b0);
        // Keep the bus observed for two cycles after done to catch ghost writes.
        repeat (2) @(negedge clk);
        done_post = (done === 1'b0) && (busy === 1'b0) && (sram_wr_mode === 1'b0) && (sram_en == 8'd0);
        dut_active = 1'b0;
        tb_owns_sram = 1'b1;

        errors_total = 0;
        if (!done_ok) begin
            $display("FAIL: DUT did not complete cleanly cycles=%0d done=%b busy=%b", cycles, done, busy);
            errors_total = errors_total + 1;
        end
        if (!done_post) begin
            $display("FAIL: DUT not idle after done done=%b busy=%b wr=%b en=%h", done, busy, sram_wr_mode, sram_en);
            errors_total = errors_total + 1;
        end
        check_output;

        // DUT internal telemetry checks.
        errors_dut = 0;
        if (dut.dbg_read_q != 16'd64) errors_dut = errors_dut + 1;
        if (dut.dbg_read_k != 16'd128) errors_dut = errors_dut + 1;
        if (dut.dbg_read_v != 16'd128) errors_dut = errors_dut + 1;
        if (dut.dbg_writes != 16'd64) errors_dut = errors_dut + 1;
        if (dut.dbg_unique_words != 16'd512) errors_dut = errors_dut + 1;
        if (dut.dbg_mac != 16'd16384) errors_dut = errors_dut + 1;
        if (dut.dbg_loader_err_count != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_pc_err_count != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_core != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_load != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_pc != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_u_overflow != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_d_range != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_u_collision != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_fifo != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_est_stale != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_hist_stale != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_err_seq != 16'd0) errors_dut = errors_dut + 1;
        if (dut.dbg_corr_enq != 16'd64) errors_dut = errors_dut + 1;
        if (dut.dbg_inv_tx_count != 16'd2) errors_dut = errors_dut + 1;

        // Bus checks.
        if (bus_read_q != 64) errors_total = errors_total + 1;
        if (bus_read_k != 128) errors_total = errors_total + 1;
        if (bus_read_v != 128) errors_total = errors_total + 1;
        if (bus_write_beats != 64) errors_total = errors_total + 1;
        if (bus_unique_words != 512) errors_total = errors_total + 1;
        if (bus_dup != 0) errors_total = errors_total + 1;
        if (bus_bad_addr != 0) errors_total = errors_total + 1;
        if (bus_bad_lane_en != 0) errors_total = errors_total + 1;
        if (bus_bad_region != 0) errors_total = errors_total + 1;
        if (bus_post_done_wr != 0) errors_total = errors_total + 1;
        if (bus_protocol_errors != 0) errors_total = errors_total + 1;
        if (errors_dut != 0) errors_total = errors_total + 1;
        if (mismatches != 0) errors_total = errors_total + 1;
        if (cycles >= MAX_CYCLES) errors_total = errors_total + 1;

        // Stress hit requirements.
        if (stress_arg != 0) begin
            if (dut.dbg_stress_row_bp_hits == 0) errors_total = errors_total + 1;
            if (dut.dbg_stress_pause_hits == 0) errors_total = errors_total + 1;
            if (dut.dbg_stress_sm_stall_hits == 0) errors_total = errors_total + 1;
            if (dut.dbg_stress_k1_delay_hit == 0) errors_total = errors_total + 1;
            if (dut.dbg_stress_write_hold_hit == 0) errors_total = errors_total + 1;
            if (ENABLE_CROSS_Q && (dut.dbg_stress_cross_delay_hit == 0)) errors_total = errors_total + 1;
            if (ENABLE_CROSS_Q && (dut.dbg_arb_conflict_cycles == 0)) errors_total = errors_total + 1;
        end

        fd_sum = $fopen("build/summary.txt", "w");
        if (fd_sum != 0) begin
            $fwrite(fd_sum, "exp_mode=%0d\n", EXP_MODE);
            $fwrite(fd_sum, "prefetch=%0d\n", ENABLE_PREFETCH);
            $fwrite(fd_sum, "cross=%0d\n", ENABLE_CROSS_Q);
            $fwrite(fd_sum, "stress=%0d\n", stress_arg);
            $fwrite(fd_sum, "status=%s\n", (errors_total == 0) ? "PASS" : "FAIL");
            $fwrite(fd_sum, "cycles=%0d\n", cycles);
            $fwrite(fd_sum, "read_q=%0d\n", bus_read_q);
            $fwrite(fd_sum, "read_k=%0d\n", bus_read_k);
            $fwrite(fd_sum, "read_v=%0d\n", bus_read_v);
            $fwrite(fd_sum, "writes=%0d\n", bus_write_beats);
            $fwrite(fd_sum, "unique_words=%0d\n", bus_unique_words);
            $fwrite(fd_sum, "mac=%0d\n", dut.dbg_mac);
            $fwrite(fd_sum, "mismatches=%0d\n", mismatches);
            $fwrite(fd_sum, "first_mismatch=%0d\n", first_mis_idx);
            $fwrite(fd_sum, "dup=%0d\n", bus_dup);
            $fwrite(fd_sum, "bad_addr=%0d\n", bus_bad_addr);
            $fwrite(fd_sum, "bad_region=%0d\n", bus_bad_region);
            $fwrite(fd_sum, "post_done_wr=%0d\n", bus_post_done_wr);
            $fwrite(fd_sum, "protocol_errors=%0d\n", bus_protocol_errors);
            $fwrite(fd_sum, "errors_dut=%0d\n", errors_dut);
            $fwrite(fd_sum, "errors_total=%0d\n", errors_total);
            $fwrite(fd_sum, "dut_cycles=%0d\n", dut.dbg_cycles);
            $fwrite(fd_sum, "done_cycle=%0d\n", dut.dbg_done_cycle);
            $fwrite(fd_sum, "first_write_cycle=%0d\n", dut.dbg_first_write_cycle);
            $fwrite(fd_sum, "last_write_cycle=%0d\n", dut.dbg_last_write_cycle);
            $fwrite(fd_sum, "dut_writes=%0d\n", dut.dbg_writes);
            $fwrite(fd_sum, "dut_unique=%0d\n", dut.dbg_unique_words);
            $fwrite(fd_sum, "dut_read_q=%0d\n", dut.dbg_read_q);
            $fwrite(fd_sum, "dut_read_k=%0d\n", dut.dbg_read_k);
            $fwrite(fd_sum, "dut_read_v=%0d\n", dut.dbg_read_v);
            $fwrite(fd_sum, "fifo_peak=%0d\n", dut.dbg_fifo_peak);
            $fwrite(fd_sum, "arb_conflict_cycles=%0d\n", dut.dbg_arb_conflict_cycles);
            $fwrite(fd_sum, "arb_max_read_block=%0d\n", dut.dbg_arb_max_read_block);
            $fwrite(fd_sum, "first_conflict_cycle=%0d\n", dut.dbg_first_conflict_cycle);
            $fwrite(fd_sum, "bank_wait_cycles=%0d\n", dut.dbg_bank_wait_cycles);
            $fwrite(fd_sum, "write_bp_cycles=%0d\n", dut.dbg_write_bp_cycles);
            $fwrite(fd_sum, "prefetch_overlap_cycles=%0d\n", dut.dbg_prefetch_overlap_cycles);
            $fwrite(fd_sum, "wait_cycles=%0d\n", dut.dbg_wait_cycles);
            $fwrite(fd_sum, "stress_row_bp_hits=%0d\n", dut.dbg_stress_row_bp_hits);
            $fwrite(fd_sum, "stress_row_bp_cycles=%0d\n", dut.dbg_stress_row_bp_cycles);
            $fwrite(fd_sum, "stress_pause_hits=%0d\n", dut.dbg_stress_pause_hits);
            $fwrite(fd_sum, "stress_pause_cycles=%0d\n", dut.dbg_stress_pause_cycles);
            $fwrite(fd_sum, "stress_sm_stall_hits=%0d\n", dut.dbg_stress_sm_stall_hits);
            $fwrite(fd_sum, "stress_sm_stall_cycles=%0d\n", dut.dbg_stress_sm_stall_cycles);
            $fwrite(fd_sum, "stress_k1_delay_hit=%0d\n", dut.dbg_stress_k1_delay_hit);
            $fwrite(fd_sum, "stress_k1_delay_cycles=%0d\n", dut.dbg_stress_k1_delay_cycles);
            $fwrite(fd_sum, "stress_write_hold_hit=%0d\n", dut.dbg_stress_write_hold_hit);
            $fwrite(fd_sum, "stress_write_hold_cycles=%0d\n", dut.dbg_stress_write_hold_cycles);
            $fwrite(fd_sum, "stress_cross_delay_hit=%0d\n", dut.dbg_stress_cross_delay_hit);
            $fwrite(fd_sum, "stress_cross_delay_cycles=%0d\n", dut.dbg_stress_cross_delay_cycles);
            $fwrite(fd_sum, "vpu_mul_lanes=%0d\n", dut.dbg_vpu_mul_lanes);
            $fwrite(fd_sum, "vpu_bypass_lanes=%0d\n", dut.dbg_vpu_bypass_lanes);
            $fwrite(fd_sum, "vpu_zero_lanes=%0d\n", dut.dbg_vpu_zero_lanes);
            $fwrite(fd_sum, "vpu_beats_mode0=%0d\n", dut.dbg_vpu_beats_mode0);
            $fwrite(fd_sum, "vpu_beats_mode1=%0d\n", dut.dbg_vpu_beats_mode1);
            $fwrite(fd_sum, "vpu_beats_mode2=%0d\n", dut.dbg_vpu_beats_mode2);
            $fwrite(fd_sum, "vpu_beats_mode3=%0d\n", dut.dbg_vpu_beats_mode3);
            $fwrite(fd_sum, "hist_writes=%0d\n", dut.dbg_hist_writes);
            $fwrite(fd_sum, "u1_writes=%0d\n", dut.dbg_u1_writes);
            $fwrite(fd_sum, "u_merges=%0d\n", dut.dbg_u_merges);
            $fwrite(fd_sum, "corr_enq=%0d\n", dut.dbg_corr_enq);
            $fwrite(fd_sum, "inv_tx=%0d\n", dut.dbg_inv_tx_count);
            $fwrite(fd_sum, "inv_even_out=%0d\n", dut.dbg_inv_even_out);
            $fwrite(fd_sum, "inv_odd_out=%0d\n", dut.dbg_inv_odd_out);
`ifdef P35_BLOCK_SM
            $fwrite(fd_sum, "sm_go_count=%0d\n", dut.u_softmax.dbg_go_count);
            $fwrite(fd_sum, "sm_exp_batches=%0d\n", dut.u_softmax.dbg_exp_batches);
            $fwrite(fd_sum, "sm_alpha_batches=%0d\n", dut.u_softmax.dbg_alpha_batches);
            $fwrite(fd_sum, "sm_p_batches=%0d\n", dut.u_softmax.dbg_p_batches);
            $fwrite(fd_sum, "sm_valid_batches=%0d\n", dut.u_softmax.dbg_valid_batches);
            $fwrite(fd_sum, "sm_txn_go=%0d\n", dut.sm_go_total_r);
            $fwrite(fd_sum, "sm_txn_alpha=%0d\n", dut.sm_alpha_total_r);
            $fwrite(fd_sum, "sm_txn_p=%0d\n", dut.sm_p_total_r);
            $fwrite(fd_sum, "sm_grp0_exp=%0d\n", dut.sm_grp0_exp_r);
            $fwrite(fd_sum, "sm_grp0_p=%0d\n", dut.sm_grp0_p_r);
            $fwrite(fd_sum, "sm_grp1_exp=%0d\n", dut.sm_grp1_exp_r);
            $fwrite(fd_sum, "sm_grp1_p=%0d\n", dut.sm_grp1_p_r);
`endif
            $fclose(fd_sum);
        end
        if (fd_trace != 0) $fclose(fd_trace);
        if (fd_cycles != 0) $fclose(fd_cycles);
        if (fd_bus != 0) $fclose(fd_bus);

        if (errors_total == 0)
            $display("PASS: exp=%0d prefetch=%0d cross=%0d stress=%0d cycles=%0d",
                     EXP_MODE, ENABLE_PREFETCH, ENABLE_CROSS_Q, stress_arg, cycles);
        else
            $display("FAIL: exp=%0d prefetch=%0d cross=%0d stress=%0d cycles=%0d mism=%0d errors=%0d dut_err=%0d proto=%0d",
                     EXP_MODE, ENABLE_PREFETCH, ENABLE_CROSS_Q, stress_arg, cycles,
                     mismatches, errors_total, errors_dut, bus_protocol_errors);
        $finish;
    end
endmodule
