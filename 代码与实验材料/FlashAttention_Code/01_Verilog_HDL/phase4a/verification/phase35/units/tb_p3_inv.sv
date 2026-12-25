`timescale 1ns/1ps
module tb_p3_inv;
    localparam integer N = 10000;
    reg clk;
    reg rst_n;
    reg start;
    wire start_ready;
    reg [20:0] d_in;
    reg tag_qb_in;
    reg [2:0] tag_row_in;
    reg out_ready;
    wire out_valid;
    wire [20:0] q_out;
    wire tag_qb_out;
    wire [2:0] tag_row_out;
    wire busy;
    wire [4:0] steps_left;

    reg [20:0] din_mem [0:N-1];
    reg [20:0] exp_mem [0:N-1];
    reg [8*256-1:0] dir;
    integer i, errors, stalls, checks, cyc, first_in_cyc, first_out_cyc;
    reg [20:0] saved_q;
    integer lat;

    p3_inv_unit dut (
        .clk(clk), .rst_n(rst_n), .start(start), .start_ready(start_ready),
        .d_in(d_in), .tag_qb_in(tag_qb_in), .tag_row_in(tag_row_in),
        .out_ready(out_ready), .out_valid(out_valid), .q_out(q_out),
        .tag_qb_out(tag_qb_out), .tag_row_out(tag_row_out),
        .busy(busy), .steps_left(steps_left)
    );
    always #5 clk = ~clk;

    task automatic run_one(input [20:0] d, input qb, input [2:0] row,
                           input integer stall_n, output [20:0] got);
        integer s;
        begin
            @(negedge clk);
            d_in = d; tag_qb_in = qb; tag_row_in = row; start = 1; out_ready = 0;
            @(posedge clk);
            while (!start_ready) @(posedge clk);
            // accepted at this edge
            @(negedge clk);
            start = 0;
            // wait for out_valid (steps ~21 cycles)
            while (!out_valid) @(negedge clk);
            got = q_out;
            if (tag_qb_out !== qb || tag_row_out !== row)
                errors = errors + 1 + 0;
            for (s = 0; s < stall_n; s = s + 1) begin
                saved_q = q_out;
                @(posedge clk); #1;
                if (!out_valid || q_out !== saved_q) begin
                    $display("FAIL: output not held during stall d=%06x", d);
                    errors = errors + 1;
                end
                @(negedge clk);
            end
            out_ready = 1;
            @(posedge clk); #1;
            @(negedge clk);
            out_ready = 0;
        end
    endtask

    initial begin
        clk = 0; rst_n = 0; start = 0; d_in = 0; tag_qb_in = 0; tag_row_in = 0; out_ready = 0;
        errors = 0; stalls = 0; checks = 0;
        if (!$value$plusargs("DIR=%s", dir)) begin
            $display("FAIL: missing +DIR"); $finish;
        end
        $readmemh({dir, "/inv_in.mem"}, din_mem);
        $readmemh({dir, "/inv_exp.mem"}, exp_mem);
        repeat (3) @(negedge clk);
        rst_n = 1;
        @(negedge clk);

        // First measurement: latency from accepted start to first out_valid.
        cyc = 0;
        @(negedge clk); d_in = din_mem[0]; start = 1; tag_qb_in = 1; tag_row_in = 3;
        @(posedge clk); while (!start_ready) @(posedge clk);
        first_in_cyc = 0;
        @(negedge clk); start = 0;
        lat = 0;
        while (!out_valid && lat < 100) begin
            @(negedge clk); lat = lat + 1;
        end
        if (out_valid !== 1'b1 || q_out !== exp_mem[0]) begin
            $display("FAIL: first inverse d=%06x exp=%06x got=%06x", din_mem[0], exp_mem[0], q_out);
            errors = errors + 1;
        end
        checks = checks + 1;
        // Stall test on first result.
        saved_q = q_out;
        repeat (4) begin
            @(posedge clk); #1;
            if (!out_valid || q_out !== saved_q) begin
                $display("FAIL: completion stall did not hold result"); errors = errors + 1;
            end
        end
        @(negedge clk); out_ready = 1;
        @(posedge clk); #1;
        @(negedge clk); out_ready = 0;

        // Back-to-back transactions with sporadic completion stalls.
        for (i = 1; i < N; i = i + 1) begin
            stalls = (i % 997 == 0) ? 2 : 0;
            run_one(din_mem[i], i[0], i[2:0], stalls, saved_q);
            if (saved_q !== exp_mem[i]) begin
                if (errors < 10)
                    $display("FAIL: inv[%0d] d=%06x exp=%06x got=%06x", i, din_mem[i], exp_mem[i], saved_q);
                errors = errors + 1;
            end
            checks = checks + 1;
        end

        // Reset in the middle of a run: no ghost output after reset.
        @(negedge clk); d_in = 21'h100000; start = 1; out_ready = 0;
        @(posedge clk); while (!start_ready) @(posedge clk);
        @(negedge clk); start = 0;
        repeat (5) @(negedge clk);
        rst_n = 0;
        repeat (2) @(negedge clk);
        if (out_valid !== 1'b0 || busy !== 1'b0) begin
            $display("FAIL: reset did not clear inverse output/busy"); errors = errors + 1;
        end
        rst_n = 1;
        repeat (30) begin
            @(posedge clk); #1;
            if (out_valid !== 1'b0) begin
                $display("FAIL: ghost inverse output after reset"); errors = errors + 1;
            end
        end
        run_one(din_mem[1], 1'b0, 3'd5, 0, saved_q);
        if (saved_q !== exp_mem[1]) begin
            $display("FAIL: post-reset inverse d=%06x exp=%06x got=%06x", din_mem[1], exp_mem[1], saved_q);
            errors = errors + 1;
        end
        checks = checks + 1;

        if (errors != 0) begin
            $display("FAIL: tb_p3_inv errors=%0d checks=%0d", errors, checks);
            $finish;
        end
        $display("PASS: tb_p3_inv count=%0d checks=%0d first_out_latency_edges=%0d", N, checks, lat);
        $finish;
    end
endmodule
