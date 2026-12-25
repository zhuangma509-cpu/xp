`timescale 1ns/1ps
// Phase 4A dot32_4a directed control: back-to-back II=1, random bubbles,
// reset before the last term with recovery, last-term inclusion and latency.
module tb_dot32_control #(
    parameter integer W     = 16,
    parameter integer SUM_F = 16,
    parameter integer SHIFT = 0
);
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;
    reg in_valid;
    reg [W-1:0] a, b;
    wire out_valid;
    wire [36:0] s_raw;

    dot32_4a #(.W(W), .SUM_F(SUM_F), .SHIFT(SHIFT)) dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw)
    );

    integer cycle_count, got_n, errors, assertions, bubbles;
    reg [36:0] got_log [0:15];
    integer got_cycle [0:15];
    integer h, nb, first_edge_cycle, last_edge_cycle;
    integer first_lat_periods, first_lat_edges, last_lat_cycles;

    function [W-1:0] ga;
        input integer id;
        input integer idx;
        reg [63:0] t;
        begin
            t = id * 37 + idx * 13 + 5;
            ga = t[W-1:0];
        end
    endfunction

    function [W-1:0] gb;
        input integer id;
        input integer idx;
        reg [63:0] t;
        begin
            t = id * 53 + idx * 29 + 11;
            gb = t[W-1:0];
        end
    endfunction

    function [36:0] expected_s;
        input integer id;
        integer idx;
        reg [63:0] sum, va, vb, sh;
        begin
            sum = 64'd0;
            for (idx = 0; idx < 32; idx = idx + 1) begin
                va = 64'd0 | ga(id, idx);
                vb = 64'd0 | gb(id, idx);
                sum = sum + va * vb;
            end
            sh = sum << SHIFT;
            expected_s = sh[36:0];
        end
    endfunction

    // Output pulse monitor (after each posedge settles).
    always @(posedge clk) begin
        #1;
        cycle_count = cycle_count + 1;
        if (out_valid === 1'b1) begin
            if (got_n < 16) begin
                got_log[got_n] = s_raw;
                got_cycle[got_n] = cycle_count;
            end
            got_n = got_n + 1;
        end else if (out_valid !== 1'b0) begin
            if (errors < 12) $display("FAIL: out_valid unknown at cycle %0d", cycle_count);
            errors = errors + 1;
        end
        if (!rst_n && out_valid !== 1'b0) begin
            if (errors < 12) $display("FAIL: out_valid not cleared during reset");
            errors = errors + 1;
        end
    end

    task expect_pulse;
        input integer idx;
        input [36:0] expval;
        begin
            assertions = assertions + 1;
            if (idx >= got_n) begin
                if (errors < 12) $display("FAIL: missing pulse idx=%0d got_n=%0d", idx, got_n);
                errors = errors + 1;
            end else if (got_log[idx] !== expval) begin
                if (errors < 12)
                    $display("FAIL: pulse idx=%0d got=%0h exp=%0h", idx, got_log[idx], expval);
                errors = errors + 1;
            end
        end
    endtask

    task send_full;
        input integer id;
        integer idx;
        begin
            for (idx = 0; idx < 32; idx = idx + 1) begin
                @(negedge clk);
                in_valid = 1'b1;
                a = ga(id, idx);
                b = gb(id, idx);
            end
        end
    endtask

    initial begin
        cycle_count = 0; got_n = 0; errors = 0; assertions = 0; bubbles = 0;
        rst_n = 1'b0; in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        repeat (3) @(posedge clk);
        @(negedge clk); rst_n = 1'b1; in_valid = 1'b0;

        // 1) Back-to-back two transactions (II=1, zero idle cycles between A and B).
        send_full(1);
        send_full(2);
        @(negedge clk); in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        repeat (3) @(negedge clk);
        assertions = assertions + 1;
        if (got_n != 2) begin
            if (errors < 12) $display("FAIL: back-to-back pulse count=%0d exp=2", got_n);
            errors = errors + 1;
        end
        expect_pulse(0, expected_s(1));
        expect_pulse(1, expected_s(2));
        assertions = assertions + 1;
        if (got_cycle[1] - got_cycle[0] != 32) begin
            if (errors < 12) $display("FAIL: back-to-back output spacing=%0d exp=32", got_cycle[1] - got_cycle[0]);
            errors = errors + 1;
        end

        // 2) Random deterministic valid bubbles: only valid beats count.
        for (h = 0; h < 32; h = h + 1) begin
            nb = (h * 7 + 3) % 3; // 0..2 bubble cycles
            repeat (nb) begin
                @(negedge clk);
                in_valid = 1'b0;
                a = ga(99, h) ^ {W{1'b1}};
                b = gb(98, h + 1);
                bubbles = bubbles + 1;
            end
            @(negedge clk);
            in_valid = 1'b1;
            a = ga(3, h);
            b = gb(3, h);
        end
        @(negedge clk); in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        repeat (3) @(negedge clk);
        assertions = assertions + 1;
        if (got_n != 3) begin
            if (errors < 12) $display("FAIL: bubble transaction pulse count=%0d exp=3", got_n);
            errors = errors + 1;
        end
        expect_pulse(2, expected_s(3));

        // 3) Reset after 31 accepted beats (before the last term); must clear
        //    count/accumulator, emit no pulse for the partial transaction, and
        //    then accept a complete fresh transaction.
        for (h = 0; h < 31; h = h + 1) begin
            @(negedge clk);
            in_valid = 1'b1;
            a = ga(4, h);
            b = gb(4, h);
        end
        // Present the 32nd beat together with synchronous reset; reset wins.
        @(negedge clk);
        rst_n = 1'b0;
        in_valid = 1'b1;
        a = ga(4, 31);
        b = gb(4, 31);
        @(posedge clk); #2;
        assertions = assertions + 1;
        if (out_valid !== 1'b0) begin
            if (errors < 12) $display("FAIL: reset edge emitted out_valid");
            errors = errors + 1;
        end
        @(negedge clk);
        rst_n = 1'b0;
        in_valid = 1'b0;
        a = {W{1'b0}}; b = {W{1'b0}};
        @(posedge clk); #2;
        assertions = assertions + 1;
        if (out_valid !== 1'b0) begin
            if (errors < 12) $display("FAIL: out_valid during second reset cycle");
            errors = errors + 1;
        end
        @(negedge clk); rst_n = 1'b1; in_valid = 1'b0;
        repeat (2) @(negedge clk);
        assertions = assertions + 1;
        if (got_n != 3) begin
            if (errors < 12) $display("FAIL: partial transaction produced pulse got_n=%0d", got_n);
            errors = errors + 1;
        end
        // Fresh transaction after reset.
        send_full(5);
        @(negedge clk); in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        repeat (3) @(negedge clk);
        assertions = assertions + 1;
        if (got_n != 4) begin
            if (errors < 12) $display("FAIL: recovery pulse count=%0d exp=4", got_n);
            errors = errors + 1;
        end
        expect_pulse(3, expected_s(5));

        // 4) Isolated latency measurement: first accepted beat to out_valid,
        //    and last accepted beat to out_valid.
        @(negedge clk);
        in_valid = 1'b1; a = ga(6, 0); b = gb(6, 0);
        @(posedge clk); #2;
        first_edge_cycle = cycle_count;
        for (h = 1; h < 32; h = h + 1) begin
            @(negedge clk);
            in_valid = 1'b1; a = ga(6, h); b = gb(6, h);
            if (h == 31) begin
                @(posedge clk); #2;
                last_edge_cycle = cycle_count;
            end
        end
        @(negedge clk); in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        repeat (3) @(negedge clk);
        assertions = assertions + 1;
        if (got_n != 5) begin
            if (errors < 12) $display("FAIL: latency transaction pulse count=%0d exp=5", got_n);
            errors = errors + 1;
        end
        expect_pulse(4, expected_s(6));
        first_lat_periods = got_cycle[4] - first_edge_cycle;
        first_lat_edges = first_lat_periods + 1;
        last_lat_cycles = got_cycle[4] - last_edge_cycle;
        assertions = assertions + 3;
        if (first_lat_periods != 32) begin
            if (errors < 12) $display("FAIL: first_latency_periods=%0d exp=32", first_lat_periods);
            errors = errors + 1;
        end
        if (first_lat_edges != 33) begin
            if (errors < 12) $display("FAIL: first_latency_edges=%0d exp=33", first_lat_edges);
            errors = errors + 1;
        end
        if (last_lat_cycles != 1) begin
            if (errors < 12) $display("FAIL: last_beat_to_out_valid=%0d exp=1", last_lat_cycles);
            errors = errors + 1;
        end

        if (errors == 0)
            $display("PASS: dot32_control W=%0d SUM_F=%0d SHIFT=%0d txns=6 bubbles=%0d assertions=%0d errors=0 first_latency_edges=%0d first_latency_periods=%0d last_beat_to_out_valid=%0d",
                     W, SUM_F, SHIFT, bubbles, assertions, first_lat_edges, first_lat_periods, last_lat_cycles);
        else
            $display("FAIL: dot32_control W=%0d SUM_F=%0d SHIFT=%0d txns=6 bubbles=%0d assertions=%0d errors=%0d first_latency_edges=%0d first_latency_periods=%0d last_beat_to_out_valid=%0d",
                     W, SUM_F, SHIFT, bubbles, assertions, errors, first_lat_edges, first_lat_periods, last_lat_cycles);
        $finish;
    end
endmodule
