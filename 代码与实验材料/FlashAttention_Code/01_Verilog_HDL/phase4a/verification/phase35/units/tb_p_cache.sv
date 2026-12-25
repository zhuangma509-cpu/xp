`timescale 1ns/1ps
// Phase-2 P cache testbench: 8x8x16 row-write / column-read register array.
// Reads p_rows.hex (16 rows x 128 bits) from working directory.
// Writes p_cache_summary.txt.
module tb_p_cache;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;
    reg fill_start_valid;
    wire fill_start_ready;
    reg [1:0] fill_tag;
    reg wr_valid;
    wire wr_ready;
    reg [2:0] wr_row;
    reg [127:0] wr_data;
    reg use_valid;
    wire use_ready;
    reg [1:0] use_tag;
    reg rel_valid;
    wire rel_ready;
    reg [1:0] rel_tag;
    reg rd_req;
    reg [2:0] rd_col;
    reg [1:0] rd_tag;
    wire [127:0] rd_data;
    wire rd_ok;
    wire [1:0] p_state;
    wire [1:0] p_tag;
    wire [7:0] p_row_valid;
    wire [7:0] dbg_wr_count;
    wire [7:0] dbg_fill_count;
    wire [15:0] dbg_use_count;
    wire [15:0] dbg_rel_count;
    wire [15:0] dbg_rd_count;
    wire err_valid;
    wire [4:0] err_code;
    wire [1:0] err_tag;
    wire [2:0] err_row;
    wire [7:0] err_count;
    reg err_clear;

    p_cache dut (
        .clk(clk), .rst_n(rst_n),
        .fill_start_valid(fill_start_valid), .fill_start_ready(fill_start_ready),
        .fill_tag(fill_tag),
        .wr_valid(wr_valid), .wr_ready(wr_ready), .wr_row(wr_row), .wr_data(wr_data),
        .use_valid(use_valid), .use_ready(use_ready), .use_tag(use_tag),
        .rel_valid(rel_valid), .rel_ready(rel_ready), .rel_tag(rel_tag),
        .rd_req(rd_req), .rd_col(rd_col), .rd_tag(rd_tag),
        .rd_data(rd_data), .rd_ok(rd_ok),
        .p_state(p_state), .p_tag(p_tag), .p_row_valid(p_row_valid),
        .dbg_wr_count(dbg_wr_count), .dbg_fill_count(dbg_fill_count),
        .dbg_use_count(dbg_use_count), .dbg_rel_count(dbg_rel_count),
        .dbg_rd_count(dbg_rd_count),
        .err_valid(err_valid), .err_code(err_code), .err_tag(err_tag),
        .err_row(err_row), .err_count(err_count), .err_clear(err_clear)
    );

    reg [127:0] prows [0:15];
    integer errors = 0;
    integer clean_fill_events = 0;
    integer clean_wr_events = 0;
    integer clean_rd_events = 0;
    integer clean_use_events = 0;
    integer clean_rel_events = 0;
    integer neg_tests = 0;
    integer snap_fills, snap_rows, snap_use, snap_rel, snap_rd;

    function [15:0] pword;
        input integer blk;
        input integer row;
        input integer col;
        begin
            pword = prows[blk*8 + row][col*16 +: 16];
        end
    endfunction

    function [127:0] col_expected;
        input integer blk;
        input integer col;
        integer r;
        begin
            col_expected = 128'd0;
            for (r = 0; r < 8; r = r + 1)
                col_expected[r*16 +: 16] = pword(blk, r, col);
        end
    endfunction

    task fail;
        begin
            $display("P_CACHE_FAIL cycle=%0t state=%0d tag=%0d", $time, p_state, p_tag);
            $finish;
        end
    endtask

    task reset_dut;
        begin
            rst_n = 1'b0;
            fill_start_valid = 1'b0; fill_tag = 2'd0;
            wr_valid = 1'b0; wr_row = 3'd0; wr_data = 128'd0;
            use_valid = 1'b0; use_tag = 2'd0;
            rel_valid = 1'b0; rel_tag = 2'd0;
            rd_req = 1'b0; rd_col = 3'd0; rd_tag = 2'd0;
            err_clear = 1'b0;
            repeat (3) @(negedge clk);
            rst_n = 1'b1;
            @(negedge clk);
        end
    endtask

    task do_fill_start;
        input [1:0] tag;
        begin
            fill_tag = tag;
            #1;
            if (!fill_start_ready) begin
                $display("P_CACHE_FAIL cycle=%0t event=FILL_NOT_READY state=%0d", $time, p_state);
                $finish;
            end
            fill_start_valid = 1'b1;
            @(negedge clk);
            fill_start_valid = 1'b0;
            if (p_state != 1 || p_tag != tag || p_row_valid != 8'h00) begin
                $display("P_CACHE_FAIL cycle=%0t event=FILL_STATE state=%0d tag=%0d rv=%02x expected_state=1 tag=%0d rv=00",
                         $time, p_state, p_tag, p_row_valid, tag);
                $finish;
            end
            clean_fill_events = clean_fill_events + 1;
        end
    endtask

    task write_row;
        input integer blk;
        input integer row;
        begin
            wr_row = row;
            wr_data = prows[blk*8 + row];
            #1;
            if (!wr_ready) begin
                $display("P_CACHE_FAIL cycle=%0t event=WR_NOT_READY blk=%0d row=%0d state=%0d rv=%02x",
                         $time, blk, row, p_state, p_row_valid);
                $finish;
            end
            wr_valid = 1'b1;
            @(negedge clk);
            wr_valid = 1'b0;
            clean_wr_events = clean_wr_events + 1;
            if (row < 7 && p_state != 1) begin
                $display("P_CACHE_FAIL cycle=%0t event=EARLY_READY blk=%0d row=%0d state=%0d", $time, blk, row, p_state);
                $finish;
            end
        end
    endtask

    task do_use;
        input [1:0] tag;
        begin
            use_tag = tag;
            #1;
            if (!use_ready) begin
                $display("P_CACHE_FAIL cycle=%0t event=USE_NOT_READY tag=%0d state=%0d ptag=%0d",
                         $time, tag, p_state, p_tag);
                $finish;
            end
            use_valid = 1'b1;
            @(negedge clk);
            use_valid = 1'b0;
            if (p_state != 3) begin
                $display("P_CACHE_FAIL cycle=%0t event=USE_STATE state=%0d expected=3", $time, p_state);
                $finish;
            end
            clean_use_events = clean_use_events + 1;
        end
    endtask

    task read_cycle;
        input integer blk;
        input integer col;
        input [1:0] tag;
        begin
            rd_col = col;
            rd_tag = tag;
            rd_req = 1'b1;
            #1;
            if (!rd_ok) begin
                $display("P_CACHE_FAIL cycle=%0t event=RD_NOT_OK blk=%0d col=%0d tag=%0d state=%0d ptag=%0d",
                         $time, blk, col, tag, p_state, p_tag);
                $finish;
            end
            if (rd_data !== col_expected(blk, col)) begin
                $display("P_CACHE_FAIL cycle=%0t module=p_cache event=COL_DATA tag=%0d col=%0d raw=%032x expected=%032x",
                         $time, tag, col, rd_data, col_expected(blk, col));
                $finish;
            end
            @(negedge clk);
            rd_req = 1'b0;
            clean_rd_events = clean_rd_events + 1;
        end
    endtask

    task do_rel;
        input [1:0] tag;
        begin
            rel_tag = tag;
            #1;
            if (!rel_ready) begin
                $display("P_CACHE_FAIL cycle=%0t event=REL_NOT_READY tag=%0d state=%0d ptag=%0d",
                         $time, tag, p_state, p_tag);
                $finish;
            end
            rel_valid = 1'b1;
            @(negedge clk);
            rel_valid = 1'b0;
            if (p_state != 0 || p_row_valid != 8'h00 || p_tag != 2'd0) begin
                $display("P_CACHE_FAIL cycle=%0t event=REL_STATE state=%0d rv=%02x tag=%0d",
                         $time, p_state, p_row_valid, p_tag);
                $finish;
            end
            clean_rel_events = clean_rel_events + 1;
        end
    endtask

    task expect_err;
        input integer code, id;
        begin
            if (!err_valid || (err_code !== code)) begin
                $display("P_CACHE_FAIL cycle=%0t event=NEG_ERR id=%0d expected_code=%0d got_valid=%0d got_code=%0d got_tag=%0d got_row=%0d",
                         $time, id, code, err_valid, err_code, err_tag, err_row);
                $finish;
            end else begin
                neg_tests = neg_tests + 1;
                $display("NEG_P_CACHE_OK id=%0d code=%0d cycle=%0t tag=%0d row=%0d",
                         id, code, $time, err_tag, err_row);
            end
        end
    endtask

    task raw_fill_start;
        input [1:0] tag;
        begin
            fill_tag = tag;
            #1;
            fill_start_valid = 1'b1;
            @(negedge clk);
            fill_start_valid = 1'b0;
        end
    endtask

    task raw_write;
        input integer blk;
        input integer row;
        begin
            wr_row = row;
            wr_data = prows[blk*8 + row];
            #1;
            wr_valid = 1'b1;
            @(negedge clk);
            wr_valid = 1'b0;
        end
    endtask

    task raw_use;
        input [1:0] tag;
        begin
            use_tag = tag;
            #1;
            use_valid = 1'b1;
            @(negedge clk);
            use_valid = 1'b0;
        end
    endtask

    task raw_rel;
        input [1:0] tag;
        begin
            rel_tag = tag;
            #1;
            rel_valid = 1'b1;
            @(negedge clk);
            rel_valid = 1'b0;
        end
    endtask

    integer pass, blk_i, row_i, col_i, i, sum_fd;
    initial begin
        rst_n = 1'b0;
        fill_start_valid = 1'b0; fill_tag = 2'd0;
        wr_valid = 1'b0; wr_row = 3'd0; wr_data = 128'd0;
        use_valid = 1'b0; use_tag = 2'd0;
        rel_valid = 1'b0; rel_tag = 2'd0;
        rd_req = 1'b0; rd_col = 3'd0; rd_tag = 2'd0;
        err_clear = 1'b0;

        $readmemh("build/p_rows.hex", prows);
        for (i = 0; i < 16; i = i + 1) begin
            if (^prows[i] === 1'bx) begin
                $display("P_CACHE_FAIL missing p_rows.hex row %0d", i);
                $finish;
            end
        end
        reset_dut;
        if (p_state != 0 || p_row_valid != 0 || fill_start_ready != 1 ||
            wr_ready != 0 || use_ready != 0 || rel_ready != 0 || rd_ok != 0) begin
            $display("P_CACHE_FAIL reset state mismatch state=%0d rv=%02x fsr=%0d wr=%0d use=%0d rel=%0d rd=%0d",
                     p_state, p_row_valid, fill_start_ready, wr_ready, use_ready, rel_ready, rd_ok);
            $finish;
        end

        // Clean block 0: tag=1
        do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        if (p_state != 2 || p_row_valid != 8'hff || p_tag != 2'b01) begin
            $display("P_CACHE_FAIL after fill state=%0d rv=%02x tag=%0d", p_state, p_row_valid, p_tag);
            $finish;
        end
        do_use(2'b01);
        // four feature-tile passes over all eight columns
        for (pass = 0; pass < 4; pass = pass + 1)
            for (col_i = 0; col_i < 8; col_i = col_i + 1)
                read_cycle(0, col_i, 2'b01);
        do_rel(2'b01);

        // Clean block 1: tag=2
        do_fill_start(2'b10);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(1, row_i);
        do_use(2'b10);
        for (col_i = 0; col_i < 8; col_i = col_i + 1)
            read_cycle(1, col_i, 2'b10);
        do_rel(2'b10);

        if (err_valid) begin
            $display("P_CACHE_FAIL unexpected err_valid during clean phase code=%0d", err_code);
            $finish;
        end
        if (clean_fill_events != 2 || clean_wr_events != 16 || clean_use_events != 2 ||
            clean_rel_events != 2 || clean_rd_events != 40) begin
            $display("P_CACHE_FAIL clean counts fill=%0d wr=%0d use=%0d rel=%0d rd=%0d",
                     clean_fill_events, clean_wr_events, clean_use_events, clean_rel_events, clean_rd_events);
            $finish;
        end
        snap_fills = clean_fill_events;
        snap_rows = clean_wr_events;
        snap_use = clean_use_events;
        snap_rel = clean_rel_events;
        snap_rd = clean_rd_events;
        $display("P_CACHE_CLEAN_OK fills=%0d rows=%0d rd=%0d", snap_fills, snap_rows, snap_rd);

        // Negative 1: fill_start while busy
        reset_dut; do_fill_start(2'b01);
        raw_fill_start(2'b10);
        expect_err(1, 1);

        // Negative 2: write when IDLE
        reset_dut;
        raw_write(0, 0);
        expect_err(2, 2);

        // Negative 3: duplicate row write
        reset_dut; do_fill_start(2'b01);
        write_row(0, 0);
        raw_write(0, 0);
        expect_err(3, 3);

        // Negative 4: use before READY
        reset_dut; do_fill_start(2'b01);
        write_row(0, 0);
        raw_use(2'b01);
        expect_err(4, 4);

        // Negative 5: use wrong tag
        reset_dut; do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        raw_use(2'b10);
        expect_err(5, 5);

        // Negative 6: duplicate use while READING
        reset_dut; do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        do_use(2'b01);
        raw_use(2'b01);
        expect_err(6, 6);

        // Negative 7: release before READING
        reset_dut; do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        raw_rel(2'b01);
        expect_err(7, 7);

        // Negative 8: release wrong tag while READING
        reset_dut; do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        do_use(2'b01);
        raw_rel(2'b10);
        expect_err(8, 8);

        // Negative 9: read while only READY
        reset_dut; do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        rd_req = 1'b1; rd_col = 3'd0; rd_tag = 2'b01;
        #1;
        if (rd_ok || rd_data !== 128'd0) begin
            $display("P_CACHE_FAIL NEG9 not protected ok=%0d data=%032x", rd_ok, rd_data);
            $finish;
        end
        @(negedge clk);
        rd_req = 1'b0;
        expect_err(9, 9);

        // Negative 10: read wrong tag while READING
        reset_dut; do_fill_start(2'b01);
        for (row_i = 0; row_i < 8; row_i = row_i + 1)
            write_row(0, row_i);
        do_use(2'b01);
        rd_req = 1'b1; rd_col = 3'd0; rd_tag = 2'b10;
        #1;
        if (rd_ok || rd_data !== 128'd0) begin
            $display("P_CACHE_FAIL NEG10 not protected ok=%0d data=%032x", rd_ok, rd_data);
            $finish;
        end
        @(negedge clk);
        rd_req = 1'b0;
        expect_err(10, 10);

        sum_fd = $fopen("build/p_cache_summary.txt", "w");
        $fdisplay(sum_fd, "clean_fills=%0d", snap_fills);
        $fdisplay(sum_fd, "clean_rows_written=%0d", snap_rows);
        $fdisplay(sum_fd, "clean_use_events=%0d", snap_use);
        $fdisplay(sum_fd, "clean_rel_events=%0d", snap_rel);
        $fdisplay(sum_fd, "clean_read_cycles=%0d", snap_rd);
        $fdisplay(sum_fd, "negative_tests=%0d", neg_tests);
        $fdisplay(sum_fd, "errors=%0d", errors);
        $fclose(sum_fd);
        $display("P_CACHE_PASS fills=%0d rows=%0d rd=%0d neg=%0d",
                 snap_fills, snap_rows, snap_rd, neg_tests);
        $finish;
    end
endmodule
