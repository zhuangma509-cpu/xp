`timescale 1ns/1ps
// Phase-2 Exp unit test: single-lane 256-entry/boundary/random vectors and
// 8-lane row wrapper continuous throughput, gaps, broadcast, backpressure.
`ifndef EXP_MODE
`define EXP_MODE 0
`endif
module tb_exp_unit;
    localparam MODE = `EXP_MODE;
    localparam MAXSINGLE = 6000;
    localparam MAXB = 64;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;

    // ---- single lane ----
    reg [36:0] d_drv;
    wire [15:0] single_exp;
    generate
        if (MODE == 0) begin : g_lut
            exp_lane_lut u_lane (.d_raw(d_drv), .exp_raw(single_exp));
        end else begin : g_base2
            exp_lane_base2 u_lane (.d_raw(d_drv), .exp_raw(single_exp));
        end
    endgenerate

    // ---- 8 lane ----
    reg in_valid;
    wire in_ready;
    reg [295:0] in_d;
    reg [15:0] in_tag;
    wire out_valid;
    reg out_ready;
    wire [127:0] out_exp;
    wire [15:0] out_tag;
    exp8_row #(.EXP_MODE(MODE), .TAG_W(16)) u_exp8 (
        .clk(clk), .rst_n(rst_n),
        .in_valid(in_valid), .in_ready(in_ready), .in_d(in_d), .in_tag(in_tag),
        .out_valid(out_valid), .out_ready(out_ready), .out_exp(out_exp), .out_tag(out_tag)
    );

    reg [36:0] sd_mem [0:MAXSINGLE-1];
    reg [15:0] se_mem [0:MAXSINGLE-1];
    reg [295:0] e8_in_mem [0:MAXB-1];
    reg [127:0] e8_out_mem [0:MAXB-1];
    reg [31:0] ctrl_mem [0:0];
    integer single_n, e8_n;
    integer errors = 0;
    integer args;
    integer idx, in_idx, out_idx, cyc, guard;
    integer first_accept_cycle, last_output_cycle;
    reg [127:0] held_exp;
    reg [15:0] held_tag;
    reg held_valid;

    task automatic reset_dut;
        begin
            rst_n = 1'b0; in_valid = 1'b0; out_ready = 1'b0;
            in_d = 296'd0; in_tag = 16'd0;
            repeat (2) @(posedge clk);
            #1; rst_n = 1'b1;
            @(posedge clk); #1;
        end
    endtask

    task automatic compare8(input [127:0] got, input [127:0] expv, input [15:0] gtag, input [15:0] etag, input integer label);
        begin
            if (got !== expv || gtag !== etag) begin
                errors = errors + 1;
                if (errors < 12)
                    $display("EXP_UNIT_FAIL mode=%0d pass=%0d lane_batch=%0d got_tag=%h exp_tag=%h got=%h exp=%h",
                             MODE, label, out_idx, gtag, etag, got, expv);
            end
        end
    endtask

    reg [36:0] got_d;
    initial begin
        $readmemh("build/single_d.hex", sd_mem);
        $readmemh("build/single_e.hex", se_mem);
        $readmemh("build/single_count.hex", ctrl_mem);
        single_n = ctrl_mem[0];
        $readmemh("build/e8_in.hex", e8_in_mem);
        $readmemh("build/e8_out.hex", e8_out_mem);
        $readmemh("build/e8_count.hex", ctrl_mem);
        e8_n = ctrl_mem[0];

        rst_n = 1'b0; in_valid = 1'b0; out_ready = 1'b0; d_drv = 37'd0;
        #2;

        // Single-lane combinational vector check
        for (idx = 0; idx < single_n; idx = idx + 1) begin
            d_drv = sd_mem[idx];
            #1;
            if (single_exp !== se_mem[idx]) begin
                errors = errors + 1;
                if (errors < 12)
                    $display("EXP_UNIT_FAIL single mode=%0d idx=%0d d=%0d got=%0d exp=%0d",
                             MODE, idx, sd_mem[idx], single_exp, se_mem[idx]);
            end
        end

        // Pass 0: continuous input/output, II=1
        reset_dut;
        in_idx = 0; out_idx = 0; cyc = 0; first_accept_cycle = -1; last_output_cycle = -1;
        while ((out_idx < e8_n || in_idx < e8_n) && cyc < (e8_n * 4 + 100)) begin
            @(negedge clk);
            if (in_idx < e8_n) begin
                in_valid = 1'b1; in_d = e8_in_mem[in_idx]; in_tag = in_idx;
            end else begin
                in_valid = 1'b0;
            end
            out_ready = 1'b1;
            #1;
            if (in_idx < e8_n && !in_ready) begin
                errors = errors + 1;
                $display("EXP_UNIT_FAIL pass0 in_ready low during continuous stream cyc=%0d", cyc);
            end
            if (in_valid && in_ready) begin
                if (first_accept_cycle < 0) first_accept_cycle = cyc;
                in_idx = in_idx + 1;
            end
            if (out_valid && out_ready) begin
                compare8(out_exp, e8_out_mem[out_idx], out_tag, out_idx, 0);
                out_idx = out_idx + 1;
                last_output_cycle = cyc;
            end
            @(posedge clk); #1;
            cyc = cyc + 1;
        end
        if (in_idx != e8_n || out_idx != e8_n) begin
            errors = errors + 1;
            $display("EXP_UNIT_FAIL pass0 counts in=%0d out=%0d n=%0d", in_idx, out_idx, e8_n);
        end
        if ((last_output_cycle - first_accept_cycle) > e8_n) begin
            errors = errors + 1;
            $display("EXP_UNIT_FAIL pass0 latency span=%0d n=%0d", last_output_cycle - first_accept_cycle, e8_n);
        end

        // Pass 1: gaps + output backpressure + hold stability
        reset_dut;
        in_idx = 0; out_idx = 0; cyc = 0; held_valid = 1'b0;
        while ((out_idx < e8_n || in_idx < e8_n) && cyc < (e8_n * 12 + 200)) begin
            @(negedge clk);
            if (in_idx < e8_n && (cyc % 5 != 1) && (cyc % 7 != 3)) begin
                in_valid = 1'b1; in_d = e8_in_mem[in_idx]; in_tag = 16'h8000 | in_idx;
            end else begin
                in_valid = 1'b0;
            end
            out_ready = ((cyc % 3) != 0);
            #1;
            // If previous cycle had an unaccepted output, it must still hold
            if (held_valid && (!out_valid || out_exp !== held_exp || out_tag !== held_tag)) begin
                errors = errors + 1;
                $display("EXP_UNIT_FAIL pass1 output not held under backpressure cyc=%0d", cyc);
            end
            if (in_valid && in_ready)
                in_idx = in_idx + 1;
            if (out_valid && out_ready) begin
                compare8(out_exp, e8_out_mem[out_idx], out_tag, 16'h8000 | out_idx, 1);
                out_idx = out_idx + 1;
                held_valid = 1'b0;
            end else if (out_valid && !out_ready) begin
                held_valid = 1'b1; held_exp = out_exp; held_tag = out_tag;
            end else begin
                held_valid = 1'b0;
            end
            @(posedge clk); #1;
            cyc = cyc + 1;
        end
        if (in_idx != e8_n || out_idx != e8_n) begin
            errors = errors + 1;
            $display("EXP_UNIT_FAIL pass1 counts in=%0d out=%0d n=%0d cyc=%0d", in_idx, out_idx, e8_n, cyc);
        end

        if (errors == 0)
            $display("EXP_UNIT_PASS mode=%0d single_vectors=%0d e8_batches=%0d span_cycles=%0d",
                     MODE, single_n, e8_n, last_output_cycle - first_accept_cycle);
        else
            $display("EXP_UNIT_FAIL mode=%0d errors=%0d", MODE, errors);
        $finish;
    end
endmodule
