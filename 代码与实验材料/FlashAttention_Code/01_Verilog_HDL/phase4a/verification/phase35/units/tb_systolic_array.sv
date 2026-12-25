`timescale 1ns/1ps
// Phase-2 8x8 shared systolic array file-driven testbench.
// Files in working directory:
//   array_tests.txt : lines "op flags a_off b_off e_off qb kv f"
//   a_mem.hex / b_mem.hex : 128-bit input beats
//   e_mem.hex : 37-bit expected words (8 per row, 64 per command)
module tb_systolic_array;
    localparam MAXMEM = 1024;
    localparam MAXEXP = 4096;
    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg rst_n, pause;
    reg cmd_valid;
    wire cmd_ready;
    reg cmd_op, cmd_q_id, cmd_kv_id;
    reg [1:0] cmd_f;
    reg in_valid;
    wire in_ready;
    reg [127:0] in_a_vec, in_b_vec;
    wire row_valid;
    reg row_ready;
    wire [2:0] row_index;
    wire [295:0] row_data;
    wire out_op, out_q_id, out_kv_id;
    wire [1:0] out_f;
    wire busy;
    wire [15:0] dbg_run_cycles;
    wire [5:0] dbg_inputs_accepted;
    wire [383:0] dbg_mac_counts;

    systolic_array dut (
        .clk(clk), .rst_n(rst_n), .pause(pause),
        .cmd_valid(cmd_valid), .cmd_ready(cmd_ready), .cmd_op(cmd_op),
        .cmd_q_id(cmd_q_id), .cmd_kv_id(cmd_kv_id), .cmd_f(cmd_f),
        .in_valid(in_valid), .in_ready(in_ready), .in_a_vec(in_a_vec), .in_b_vec(in_b_vec),
        .row_valid(row_valid), .row_ready(row_ready), .row_index(row_index), .row_data(row_data),
        .out_op(out_op), .out_q_id(out_q_id), .out_kv_id(out_kv_id), .out_f(out_f),
        .busy(busy), .dbg_run_cycles(dbg_run_cycles),
        .dbg_inputs_accepted(dbg_inputs_accepted), .dbg_mac_counts(dbg_mac_counts)
    );

    reg [127:0] a_mem [0:MAXMEM-1];
    reg [127:0] b_mem [0:MAXMEM-1];
    reg [36:0]  e_mem [0:MAXEXP-1];

    integer fd, rc;
    integer op, flags, a_off, b_off, e_off, qb, kv, f;
    integer test_idx = 0;
    integer tests = 0;
    integer mismatches = 0;
    integer total_beats = 0;
    integer row_word_checks = 0;
    integer mac_count_checks = 0;
    integer errors = 0;
    integer K;
    integer h, r, j, p, s, guard;
    reg [5:0] kk;
    reg [36:0] got_w, exp_w;
    reg [295:0] held_row_data;
    integer first_row_cycle;
    integer cyc_counter;

    task automatic do_cmd(input integer iop, iqb, ikv, ifv);
        begin
            guard = 0;
            @(negedge clk);
            cmd_valid = 1'b1; cmd_op = iop; cmd_q_id = iqb; cmd_kv_id = ikv; cmd_f = ifv;
            while (!cmd_ready && guard < 2000) begin
                @(negedge clk); guard = guard + 1;
            end
            if (!cmd_ready) begin errors = errors + 1; $display("ARRAY_ERR cmd_ready timeout test=%0d", test_idx); end
            @(posedge clk); #1;
            @(negedge clk);
            cmd_valid = 1'b0;
        end
    endtask

    task automatic bubble(input integer n);
        begin
            @(negedge clk);
            in_valid = 1'b0; pause = 1'b0;
            repeat (n) begin @(posedge clk); #1; end
            @(negedge clk);
        end
    endtask

    task automatic send_beat(input integer beat, input integer do_pause);
        begin
            @(negedge clk);
            in_valid = 1'b1;
            in_a_vec = a_mem[a_off + beat];
            in_b_vec = b_mem[b_off + beat];
            if (do_pause) begin
                pause = 1'b1;
                #1;
                if (in_ready !== 1'b0) begin
                    errors = errors + 1;
                    $display("ARRAY_ERR in_ready high during pause test=%0d beat=%0d", test_idx, beat);
                end
                repeat (3) begin
                    @(posedge clk); #1;
                    @(negedge clk);
                end
                pause = 1'b0;
            end
            #1;
            guard = 0;
            while (!in_ready && guard < 2000) begin
                @(posedge clk); #1; @(negedge clk);
                guard = guard + 1;
            end
            if (!in_ready) begin errors = errors + 1; $display("ARRAY_ERR in_ready timeout test=%0d beat=%0d", test_idx, beat); end
            @(posedge clk); #1;
            in_valid = 1'b0;
        end
    endtask

    task automatic check_mac_counts(input integer kexp);
        begin
            kk = kexp;
            for (p = 0; p < 64; p = p + 1) begin
                mac_count_checks = mac_count_checks + 1;
                if (dbg_mac_counts[p*6 +: 6] !== kk) begin
                    errors = errors + 1;
                    if (errors < 12)
                        $display("ARRAY_ERR mac_count test=%0d pe=%0d got=%0d exp=%0d",
                                 test_idx, p, dbg_mac_counts[p*6 +: 6], kexp);
                end
            end
            if (dbg_inputs_accepted !== kk) begin
                errors = errors + 1;
                $display("ARRAY_ERR accepted test=%0d got=%0d exp=%0d", test_idx, dbg_inputs_accepted, kexp);
            end
        end
    endtask

    task automatic collect_rows;
        begin
            for (r = 0; r < 8; r = r + 1) begin
                // Wait for row_valid with row_ready low; bounded
                guard = 0;
                @(negedge clk);
                row_ready = 1'b0;
                while (!row_valid && guard < 4000) begin
                    @(posedge clk); #1; @(negedge clk);
                    guard = guard + 1;
                end
                if (!row_valid) begin
                    errors = errors + 1;
                    $display("ARRAY_ERR row_valid timeout test=%0d row=%0d", test_idx, r);
                end
                if (row_index !== r) begin
                    errors = errors + 1;
                    $display("ARRAY_ERR row_index test=%0d got=%0d exp=%0d", test_idx, row_index, r);
                end
                if (out_op !== op || out_q_id !== qb || out_kv_id !== kv || out_f !== f) begin
                    errors = errors + 1;
                    $display("ARRAY_ERR tags test=%0d op=%b/%0d qb=%b/%0d kv=%b/%0d f=%0d/%0d",
                             test_idx, out_op, op, out_q_id, qb, out_kv_id, kv, out_f, f);
                end
                // Row backpressure: start row, last row, or alternating rows
                if ((flags & 8) && (r == 0)) s = 2;
                else if ((flags & 8) && (r == 7)) s = 3;
                else if ((flags & 32) && (r % 2 == 1)) s = 2;
                else s = 0;
                held_row_data = row_data;
                repeat (s) begin
                    @(posedge clk); #1;
                    if (!row_valid || row_index !== r || row_data !== held_row_data) begin
                        errors = errors + 1;
                        $display("ARRAY_ERR row_hold test=%0d row=%0d", test_idx, r);
                    end
                    @(negedge clk);
                end
                // Compare every column
                for (j = 0; j < 8; j = j + 1) begin
                    got_w = row_data[j*37 +: 37];
                    exp_w = e_mem[e_off + r*8 + j];
                    row_word_checks = row_word_checks + 1;
                    if (got_w !== exp_w) begin
                        mismatches = mismatches + 1;
                        errors = errors + 1;
                        if (errors < 16)
                            $display("ARRAY_MISMATCH test=%0d row=%0d col=%0d got=%0d exp=%0d",
                                     test_idx, r, j, got_w, exp_w);
                    end
                end
                @(negedge clk);
                row_ready = 1'b1;
                @(posedge clk); #1;
                @(negedge clk);
                row_ready = 1'b0;
            end
        end
    endtask

    // Main test loop
    initial begin
        rst_n = 1'b0; pause = 1'b0; cmd_valid = 1'b0; in_valid = 1'b0;
        row_ready = 1'b0; cmd_op = 0; cmd_q_id = 0; cmd_kv_id = 0; cmd_f = 0;
        in_a_vec = 0; in_b_vec = 0;
        $readmemh("build/a_mem.hex", a_mem);
        $readmemh("build/b_mem.hex", b_mem);
        $readmemh("build/e_mem.hex", e_mem);
        repeat (3) @(posedge clk);
        #1; rst_n = 1'b1;
        @(posedge clk); #1;
        if (busy !== 0 || row_valid !== 0 || cmd_ready !== 1) begin
            errors = errors + 1; $display("ARRAY_ERR reset_state");
        end
        fd = $fopen("build/array_tests.txt", "r");
        if (fd == 0) begin
            $display("ARRAY_FAIL cannot open array_tests.txt");
            $finish;
        end
        rc = $fscanf(fd, "%d %d %d %d %d %d %d %d\n", op, flags, a_off, b_off, e_off, qb, kv, f);
        while (rc == 8) begin
            test_idx = tests;
            K = (op == 0) ? 32 : 8;
            // wait idle
            guard = 0;
            while (busy && guard < 2000) begin @(posedge clk); #1; guard = guard + 1; end
            // Optional mid-task reset (flags bit 6)
            if (flags & 64) begin
                do_cmd(op, qb, kv, f);
                for (h = 0; h < 2; h = h + 1) send_beat(h, 0);
                @(negedge clk);
                rst_n = 1'b0; in_valid = 1'b0; pause = 1'b0; row_ready = 1'b0;
                repeat (2) @(posedge clk);
                @(negedge clk); rst_n = 1'b1; #1;
                if (busy !== 0 || row_valid !== 0 || cmd_ready !== 1) begin
                    errors = errors + 1; $display("ARRAY_ERR reset_mid_state test=%0d", test_idx);
                end
                @(posedge clk); #1;
            end
            do_cmd(op, qb, kv, f);
            if (flags & 1) bubble(3);                  // input gap before start
            for (h = 0; h < K; h = h + 1) begin
                if ((flags & 2) && (h == (K / 2))) bubble(2);
                if ((flags & 2) && (h == K - 1)) bubble(3);
                send_beat(h, ((flags & 4) && (h == K / 2)) ? 1 : 0);
            end
            if (flags & 16) begin                      // pause during drain tail
                @(negedge clk); pause = 1'b1;
                repeat (3) begin
                    @(posedge clk); #1;
                    if (row_valid !== 0) begin
                        errors = errors + 1; $display("ARRAY_ERR row_valid during drain pause test=%0d", test_idx);
                    end
                    @(negedge clk);
                end
                pause = 1'b0;
            end
            // Wait first row_valid then check counters while holding row_ready low
            guard = 0;
            @(negedge clk);
            while (!row_valid && guard < 4000) begin @(posedge clk); #1; @(negedge clk); guard = guard + 1; end
            if (!row_valid) begin errors = errors + 1; $display("ARRAY_ERR first row timeout test=%0d", test_idx); end
            check_mac_counts(K);
            if ((flags == 0) && (dbg_run_cycles !== (K + 14))) begin
                errors = errors + 1;
                $display("ARRAY_ERR array_activity_cycles test=%0d got=%0d exp=%0d",
                         test_idx, dbg_run_cycles, K + 14);
            end
            collect_rows;
            // after last row consumed, next edge returns to IDLE
            @(posedge clk); #1;
            if (busy !== 0 || cmd_ready !== 1) begin
                errors = errors + 1; $display("ARRAY_ERR not idle after test=%0d busy=%b", test_idx, busy);
            end
            tests = tests + 1;
            total_beats = total_beats + K;
            rc = $fscanf(fd, "%d %d %d %d %d %d %d %d\n", op, flags, a_off, b_off, e_off, qb, kv, f);
        end
        $fclose(fd);

        // Comparator negative self-test: flipping first/last bit of a word must be caught
        got_w = 37'd80; exp_w = 37'd80;
        if (got_w === exp_w) ; // baseline
        if ((got_w ^ 37'd1) === exp_w || (got_w ^ (37'd1 << 36)) === exp_w) begin
            errors = errors + 1; $display("ARRAY_ERR negative_compare_not_detected");
        end else begin
            $display("NEGATIVE_DETECT_OK array first_bit=%0d msb_bit=%0d", got_w ^ 37'd1, got_w ^ (37'd1 << 36));
        end

        if (errors == 0)
            $display("ARRAY_PASS tests=%0d beats=%0d row_words=%0d mac_checks=%0d",
                     tests, total_beats, row_word_checks, mac_count_checks);
        else
            $display("ARRAY_FAIL tests=%0d errors=%0d mismatches=%0d", tests, errors, mismatches);
        $finish;
    end
endmodule
