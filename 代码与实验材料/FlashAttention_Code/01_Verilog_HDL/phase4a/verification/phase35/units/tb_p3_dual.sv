`timescale 1ns/1ps
module tb_p3_dual;
    localparam integer N = 10000;
    localparam integer NTX = N / 8;
    reg clk, rst_n, start, qb_in, accept_en;
    reg [8*21-1:0] d_in;
    wire start_ready, busy;
    wire [7:0] r_valid;
    wire [8*21-1:0] r_out;
    wire dbg_done_valid, dbg_done_qb;
    wire [8*21-1:0] dbg_done_r;
    wire [15:0] dbg_tx_count;
    wire [15:0] dbg_even_out_count, dbg_odd_out_count;

    reg [20:0] din_mem [0:N-1];
    reg [20:0] exp_mem [0:N-1];
    reg [8*256-1:0] dir;

    p3_inverse_dual dut (
        .clk(clk), .rst_n(rst_n), .start(start), .start_ready(start_ready),
        .qb_in(qb_in), .d_in(d_in), .accept_en(accept_en), .busy(busy),
        .r_valid(r_valid), .r_out(r_out), .dbg_done_valid(dbg_done_valid),
        .dbg_done_qb(dbg_done_qb), .dbg_done_r(dbg_done_r),
        .dbg_tx_count(dbg_tx_count),
        .dbg_even_out_count(dbg_even_out_count),
        .dbg_odd_out_count(dbg_odd_out_count)
    );
    always #5 clk = ~clk;
    always @(posedge clk) cyc <= cyc + 1;

    integer cyc, errors, txs_checked, stall_tx, reset_tx;
    integer first_latency, last_done_cyc;
    integer i, j, guard;
    reg [7:0] seen_mask;
    reg [20:0] exp_cur [0:7];
    reg [20:0] got_cur [0:7];
    reg prev_done;
    integer done_pulses;
    integer t_start_cyc;

    task automatic check_row;
        input integer row;
        begin
            if (r_out[row*21 +: 21] !== exp_cur[row]) begin
                if (errors < 12)
                    $display("FAIL: dual row=%0d got=%06x exp=%06x r_valid=%02x cyc=%0d",
                             row, r_out[row*21 +: 21], exp_cur[row], r_valid, cyc);
                errors = errors + 1;
            end
        end
    endtask

    task automatic run_tx;
        input integer idx;
        input integer stall_cycles;
        input integer use_reset;
        integer k, t;
        reg [7:0] rv_prev;
        begin
            for (k = 0; k < 8; k = k + 1) begin
                exp_cur[k] = exp_mem[idx*8+k];
                d_in[k*21 +: 21] = din_mem[idx*8+k];
            end
            qb_in = idx[0];
            // Wait until controller is ready.
            guard = 0;
            while (!start_ready && guard < 1000) begin
                @(negedge clk); guard = guard + 1;
            end
            if (!start_ready) begin
                $display("FAIL: start_ready timeout tx=%0d cyc=%0d", idx, cyc);
                errors = errors + 1;
            end
            start = 1;
            @(posedge clk); #1;
            @(negedge clk); start = 0;
            t_start_cyc = cyc;
            seen_mask = 8'd0;
            // Optional completion stall: block accept_en early.
            if (stall_cycles > 0) begin
                accept_en = 0;
                for (t = 0; t < stall_cycles; t = t + 1) begin
                    @(posedge clk); #1;
                    if (!busy) begin
                        // If units finished and stalled, busy stays high.
                        $display("FAIL: busy dropped while stalled tx=%0d t=%0d", idx, t);
                        errors = errors + 1;
                    end
                    if (r_valid !== 8'd0) begin
                        $display("FAIL: r_valid changed under accept_en=0 tx=%0d rv=%02x", idx, r_valid);
                        errors = errors + 1;
                    end
                    @(negedge clk);
                end
                accept_en = 1;
            end
            // Run until all rows valid and done pulse observed.
            rv_prev = 8'd0;
            guard = 0;
            done_pulses = 0;
            while (guard < 4000) begin
                @(posedge clk); #1;
                if (dbg_done_valid) begin
                    done_pulses = done_pulses + 1;
                    if (dbg_done_qb !== idx[0]) begin
                        $display("FAIL: done qb mismatch tx=%0d got=%0d", idx, dbg_done_qb);
                        errors = errors + 1;
                    end
                    for (k = 0; k < 8; k = k + 1)
                        if (dbg_done_r[k*21 +: 21] !== exp_cur[k]) begin
                            if (errors < 12)
                                $display("FAIL: done_r row=%0d got=%06x exp=%06x tx=%0d",
                                         k, dbg_done_r[k*21 +: 21], exp_cur[k], idx);
                            errors = errors + 1;
                        end
                end
                // Check newly valid bits.
                for (k = 0; k < 8; k = k + 1) begin
                    if (r_valid[k] && !seen_mask[k]) begin
                        seen_mask[k] = 1'b1;
                        check_row(k);
                    end
                end
                if (r_valid == 8'hff && !busy) begin
                    last_done_cyc = cyc;
                    guard = 4000;
                end else begin
                    guard = guard + 1;
                    if (use_reset && guard == 7) begin
                        // Assert reset mid-run, verify cancel, then abort tx.
                        rst_n = 0;
                        @(posedge clk); #1;
                        if (r_valid !== 8'd0 || busy !== 1'b0 || dbg_done_valid !== 1'b0) begin
                            $display("FAIL: reset did not clear dual state rv=%02x busy=%0d", r_valid, busy);
                            errors = errors + 1;
                        end
                        @(negedge clk); @(negedge clk);
                        rst_n = 1;
                        repeat (4) @(posedge clk);
                        #1;
                        if (busy !== 1'b0 || r_valid !== 8'd0 || dbg_done_valid !== 1'b0) begin
                            $display("FAIL: ghost after dual reset busy=%0d rv=%02x", busy, r_valid);
                            errors = errors + 1;
                        end
                        reset_tx = reset_tx + 1;
                        guard = 4001;
                    end
                end
                @(negedge clk);
            end
            if (guard == 4000) begin
                if (idx < 6 || idx % 125 == 0)
                    $display("PASSTX tx=%0d cycles=%0d", idx, last_done_cyc - t_start_cyc);
                txs_checked = txs_checked + 1;
            end else if (guard == 4001) begin
                $display("RSTTX tx=%0d", idx);
            end else begin
                $display("FAIL: tx timeout/missing done tx=%0d rv=%02x busy=%0d cyc=%0d",
                         idx, r_valid, busy, cyc);
                errors = errors + 1;
            end
            if (done_pulses != 1 && guard == 4000) begin
                $display("FAIL: done pulse count=%0d tx=%0d", done_pulses, idx);
                errors = errors + 1;
            end
        end
    endtask

    initial begin
        clk = 0; rst_n = 0; start = 0; qb_in = 0; accept_en = 1; d_in = 0;
        errors = 0; txs_checked = 0; stall_tx = 0; reset_tx = 0;
        cyc = 0; first_latency = -1; last_done_cyc = 0;
        if (!$value$plusargs("DIR=%s", dir)) begin $display("FAIL: missing +DIR"); $finish; end
        $readmemh({dir, "/inv_in.mem"}, din_mem);
        $readmemh({dir, "/inv_exp.mem"}, exp_mem);
        repeat (3) @(negedge clk);
        rst_n = 1;
        @(negedge clk);
        // First tx with no stall to measure latency profile, then stall/back-to-back.
        run_tx(0, 0, 0);
        // Second tx immediately without reset, with completion stall.
        run_tx(1, 25, 0);
        // More stall cases: stall durations hit varying completion points.
        run_tx(2, 5, 0);
        run_tx(3, 70, 0);
        // Mid-run reset transaction followed by clean transaction.
        run_tx(4, 0, 1);
        run_tx(5, 0, 0);
        // Remaining vector transactions back-to-back, periodic stalls.
        for (i = 6; i < NTX; i = i + 1) begin
            if (i % 137 == 0)
                run_tx(i, (i % 7) + 12, 0);
            else
                run_tx(i, 0, 0);
        end
        if (dbg_even_out_count + dbg_odd_out_count != ((txs_checked - 4) * 8)) begin
            $display("FAIL: output count mismatch even=%0d odd=%0d checked=%0d",
                     dbg_even_out_count, dbg_odd_out_count, txs_checked);
            errors = errors + 1;
        end
        if (errors != 0) begin
            $display("FAIL: tb_p3_dual errors=%0d txs=%0d", errors, txs_checked);
            $finish;
        end
        $display("PASS: tb_p3_dual txs=%0d rows=%0d even=%0d odd=%0d tx_count=%0d",
                 txs_checked, txs_checked*8, dbg_even_out_count, dbg_odd_out_count, dbg_tx_count);
        $finish;
    end
endmodule
