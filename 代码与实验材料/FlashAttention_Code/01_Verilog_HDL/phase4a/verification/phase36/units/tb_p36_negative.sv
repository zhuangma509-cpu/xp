`timescale 1ns/1ps
// Negative monitor tests: each fault is injected on the test-side proxy /
// expected mirror feeding p3_flow_monitor; the monitor must report the exact
// predicted first-error kind and cycle.  No DUT RTL is modified.
module tb_p36_negative;
    reg clk, rst_n, clear, active;
    reg [31:0] tb_cycle;
    always #5 clk = ~clk;

    reg [10:0] out_base;
    reg wr_valid;
    reg [7:0] wr_en;
    reg [87:0] wr_addr;
    reg [127:0] wr_data;
    reg wr_tag_qb;
    reg [1:0] wr_tag_f;
    reg [2:0] wr_tag_row;
    reg done, busy;
    reg [4:0] state;
    reg pv_valid, pv_ready, pv_qb, pv_kb;
    reg [1:0] pv_f;
    reg [2:0] pv_row;
    reg hist_wr_valid, hist_wr_qb;
    reg [1:0] hist_wr_f;
    reg [2:0] hist_wr_row;
    reg exp_we;
    reg [8:0] exp_waddr;
    reg [15:0] exp_wdata;

    wire err_valid;
    wire [7:0] err_kind;
    wire [31:0] err_cycle;
    wire [15:0] err_addr;
    wire [31:0] err_exp, err_actual;
    wire [15:0] written_count, beat_count;
    wire legal_done_seen;

    wire [31:0] mon_cycle = tb_cycle + 32'd1;

    p3_flow_monitor mon (
        .clk(clk), .rst_n(rst_n), .clear(clear), .cycle(mon_cycle),
        .active(active), .out_base(out_base),
        .wr_valid(wr_valid), .wr_en(wr_en), .wr_addr(wr_addr), .wr_data(wr_data),
        .wr_tag_qb(wr_tag_qb), .wr_tag_f(wr_tag_f), .wr_tag_row(wr_tag_row),
        .done(done), .busy(busy), .state(state),
        .pv_valid(pv_valid), .pv_ready(pv_ready), .pv_qb(pv_qb), .pv_kb(pv_kb),
        .pv_f(pv_f), .pv_row(pv_row),
        .hist_wr_valid(hist_wr_valid), .hist_wr_qb(hist_wr_qb),
        .hist_wr_f(hist_wr_f), .hist_wr_row(hist_wr_row),
        .exp_we(exp_we), .exp_waddr(exp_waddr), .exp_wdata(exp_wdata),
        .err_valid(err_valid), .err_kind(err_kind), .err_cycle(err_cycle),
        .err_addr(err_addr), .err_exp(err_exp), .err_actual(err_actual),
        .written_count(written_count), .beat_count(beat_count),
        .legal_done_seen(legal_done_seen)
    );

    integer errors;
    integer b, l, f, r, idx;
    integer exp_cycle;
    reg [10:0] a;
    reg [15:0] d;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) tb_cycle <= 32'd0;
        else tb_cycle <= tb_cycle + 32'd1;
    end

    function [15:0] exp_word;
        input integer widx;
        begin
            exp_word = (widx * 257 + 16'h1234) & 16'hFFFF;
        end
    endfunction

    task begin_case;
        begin
            @(negedge clk);
            clear = 1'b1; active = 1'b0;
            wr_valid = 0; wr_en = 0; wr_addr = 0; wr_data = 0;
            wr_tag_qb = 0; wr_tag_f = 0; wr_tag_row = 0;
            done = 0; busy = 1; state = 0;
            pv_valid = 0; pv_ready = 0; pv_qb = 0; pv_kb = 0; pv_f = 0; pv_row = 0;
            hist_wr_valid = 0; hist_wr_qb = 0; hist_wr_f = 0; hist_wr_row = 0;
            exp_we = 0; exp_waddr = 0; exp_wdata = 0;
            @(negedge clk);
            clear = 1'b0; active = 1'b1;
        end
    endtask

    task set_beat_fields;
        input integer beat;
        input integer dup_mode;
        input integer miss_mode;
        input integer tag_mode;
        input integer illegal_mode;
        begin
            wr_valid = 1'b1;
            wr_en = 8'hff;
            wr_tag_qb = (beat >= 32) ? 1'b1 : 1'b0;
            wr_tag_f = ((beat % 32) / 8);
            wr_tag_row = (beat % 8);
            if (tag_mode != 0 && beat == 9)
                wr_tag_qb = ~wr_tag_qb;
            for (l = 0; l < 8; l = l + 1) begin
                idx = beat * 8 + l;
                a = idx[10:0];
                d = exp_word(idx);
                if (dup_mode != 0 && beat == 12 && l == 0) begin
                    a = 11'd0;
                    d = exp_word(0);
                end
                if (miss_mode != 0 && beat == 10 && l == 3)
                    wr_en[l] = 1'b0;
                if (illegal_mode != 0 && beat == 5 && l == 2)
                    a = 11'd2047;
                wr_addr[l*11 +: 11] = a;
                wr_data[l*16 +: 16] = d;
            end
        end
    endtask

    task check_expected;
        input [8*32-1:0] name;
        input [7:0] kind;
        input integer cyc;
        begin
            if (err_valid === 1'b1 && err_kind === kind && err_cycle === cyc) begin
                $display("FIRST_ASSERT %0s kind=%0d cycle=%0d expected_cycle=%0d addr=%0d exp=0x%08x actual=0x%08x",
                         name, err_kind, err_cycle, cyc, err_addr, err_exp, err_actual);
                $display("EXPECTED_FAIL_OK %0s kind=%0d cycle=%0d", name, err_kind, err_cycle);
            end else begin
                $display("FAIL: %0s expected kind=%0d cycle=%0d got valid=%b kind=%0d cycle=%0d",
                         name, kind, cyc, err_valid, err_kind, err_cycle);
                errors = errors + 1;
            end
        end
    endtask

    task load_expected_all;
        begin
            @(negedge clk);
            for (idx = 0; idx < 512; idx = idx + 1) begin
                exp_we = 1'b1; exp_waddr = idx[8:0]; exp_wdata = exp_word(idx);
                @(negedge clk);
            end
            exp_we = 1'b0;
        end
    endtask

    task set_expected_word;
        input integer widx;
        input [15:0] val;
        begin
            @(negedge clk);
            exp_we = 1'b1; exp_waddr = widx[8:0]; exp_wdata = val;
            @(negedge clk);
            exp_we = 1'b0;
        end
    endtask

    initial begin
        clk = 0; rst_n = 0; errors = 0;
        clear = 0; active = 0; out_base = 11'd0;
        wr_valid = 0; wr_en = 0; wr_addr = 0; wr_data = 0;
        wr_tag_qb = 0; wr_tag_f = 0; wr_tag_row = 0;
        done = 0; busy = 1; state = 0;
        pv_valid = 0; pv_ready = 0; pv_qb = 0; pv_kb = 0; pv_f = 0; pv_row = 0;
        hist_wr_valid = 0; hist_wr_qb = 0; hist_wr_f = 0; hist_wr_row = 0;
        exp_we = 0; exp_waddr = 0; exp_wdata = 0;
        repeat (3) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);
        load_expected_all;

        // ---- Legal nominal flow: no monitor error. ----
        begin_case;
        for (b = 0; b < 64; b = b + 1) begin
            set_beat_fields(b, 0, 0, 0, 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        for (f = 0; f < 4; f = f + 1) begin
            for (r = 0; r < 8; r = r + 1) begin
                hist_wr_valid = 1'b1; hist_wr_qb = 0; hist_wr_f = f[1:0]; hist_wr_row = r[2:0];
                @(negedge clk);
                hist_wr_valid = 1'b0;
                pv_valid = 1'b1; pv_ready = 1'b1; pv_qb = 0; pv_kb = 1;
                pv_f = f[1:0]; pv_row = r[2:0];
                @(negedge clk);
                pv_valid = 1'b0; pv_ready = 1'b0;
            end
        end
        done = 1'b1; busy = 1'b0;
        @(negedge clk);
        done = 1'b0; busy = 1'b1;
        if (err_valid === 1'b0 && legal_done_seen === 1'b1 &&
            written_count == 16'd512 && beat_count == 16'd64) begin
            $display("NOMINAL_OK written=%0d beats=%0d legal_done=%b", written_count, beat_count, legal_done_seen);
        end else begin
            $display("FAIL: nominal flow valid=%b kind=%0d cycle=%0d written=%0d beats=%0d done=%b",
                     err_valid, err_kind, err_cycle, written_count, beat_count, legal_done_seen);
            errors = errors + 1;
        end

        // ---- 1) Flip one expected word (mirror addr 18) ----
        set_expected_word(18, exp_word(18) ^ 16'h0001);
        begin_case;
        for (b = 0; b < 64; b = b + 1) begin
            if (b == 2) exp_cycle = mon_cycle;
            set_beat_fields(b, 0, 0, 0, 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        check_expected("flip_expected_word", 8'd1, exp_cycle);
        set_expected_word(18, exp_word(18));

        // ---- 2) Wrong tag at beat 9 ----
        begin_case;
        for (b = 0; b <= 9; b = b + 1) begin
            if (b == 9) exp_cycle = mon_cycle;
            set_beat_fields(b, 0, 0, 1, 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        check_expected("wrong_tag", 8'd2, exp_cycle);

        // ---- 3) Duplicate write at beat 12 (lane0 repeats word 0) ----
        begin_case;
        for (b = 0; b <= 12; b = b + 1) begin
            if (b == 12) exp_cycle = mon_cycle;
            set_beat_fields(b, 1, 0, 0, 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        check_expected("duplicate_write", 8'd3, exp_cycle);

        // ---- 4) Missing write: one lane disabled, done after all 64 slots ----
        begin_case;
        for (b = 0; b < 64; b = b + 1) begin
            set_beat_fields(b, 0, 1, 0, 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        done = 1'b1; busy = 1'b0; exp_cycle = mon_cycle;
        @(negedge clk);
        done = 1'b0; busy = 1'b1;
        check_expected("missing_write", 8'd4, exp_cycle);

        // ---- 5) Early done after only 20 write beats ----
        begin_case;
        for (b = 0; b < 20; b = b + 1) begin
            set_beat_fields(b, 0, 0, 0, 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        done = 1'b1; busy = 1'b0; exp_cycle = mon_cycle;
        @(negedge clk);
        done = 1'b0; busy = 1'b1;
        check_expected("early_done", 8'd5, exp_cycle);

        // ---- 6) Early history read: PV1 valid with no committed history ----
        begin_case;
        pv_valid = 1'b1; pv_ready = 1'b1; pv_qb = 0; pv_kb = 1; pv_f = 0; pv_row = 0;
        exp_cycle = mon_cycle;
        @(negedge clk);
        pv_valid = 1'b0; pv_ready = 1'b0;
        check_expected("early_hist_read", 8'd6, exp_cycle);

        // ---- 7) Invalid FSM state ----
        begin_case;
        state = 5'd31; exp_cycle = mon_cycle;
        @(negedge clk);
        state = 5'd0;
        check_expected("invalid_state", 8'd7, exp_cycle);

        // ---- 8) Illegal address enable: lane2 enabled with out-of-region address ----
        begin_case;
        for (b = 0; b <= 5; b = b + 1) begin
            if (b == 5) exp_cycle = mon_cycle;
            set_beat_fields(b, 0, 0, 0, (b == 5) ? 1 : 0);
            @(negedge clk);
        end
        wr_valid = 1'b0;
        check_expected("illegal_address_enable", 8'd2, exp_cycle);

        active = 1'b0;
        if (errors == 0)
            $display("PASS: tb_p36_negative nominal=1 expected_fail_ok=8 errors=0");
        else
            $display("FAIL: tb_p36_negative errors=%0d", errors);
        $finish;
    end
endmodule
