`timescale 1ns/1ps
// Phase 4A dot32_4a full vector testbench.
// Feeds 32 serial beats per (row,key) dot back-to-back and compares each
// out_valid result against build/exp_s_raw.mem in stream order.
module tb_dot32_core #(
    parameter integer W       = 16,
    parameter integer SUM_F   = 16,
    parameter integer SHIFT   = 0,
    parameter integer NCASES  = 152
);
    localparam integer MAX_CASES = 152;
    localparam integer TOTAL_DOTS = NCASES * 256;
    localparam integer TOTAL_BEATS = TOTAL_DOTS * 32;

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

    reg [W-1:0] q_mem [0:MAX_CASES*512-1];
    reg [W-1:0] k_mem [0:MAX_CASES*512-1];
    reg [36:0]  s_mem [0:MAX_CASES*256-1];
    integer i, ci, row, key, h, fd, rc;
    integer out_idx, errors, assertions, first_idx;
    reg [36:0] first_got, first_exp;

    task check_out;
        begin
            if (out_valid === 1'b1) begin
                assertions = assertions + 1;
                if (out_idx >= TOTAL_DOTS) begin
                    if (errors < 12)
                        $display("FAIL: unexpected extra out_valid idx=%0d raw=%0d", out_idx, s_raw);
                    if (errors == 0) first_idx = out_idx;
                    errors = errors + 1;
                end else if (s_raw !== s_mem[out_idx]) begin
                    if (errors < 12)
                        $display("FAIL: dot idx=%0d got=%0h exp=%0h", out_idx, s_raw, s_mem[out_idx]);
                    if (errors == 0) begin
                        first_idx = out_idx; first_got = s_raw; first_exp = s_mem[out_idx];
                    end
                    errors = errors + 1;
                end
                out_idx = out_idx + 1;
            end
        end
    endtask

    initial begin
        rst_n = 1'b0; in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        out_idx = 0; errors = 0; assertions = 0; first_idx = -1;
        fd = $fopen("build/q_narrow.mem", "r");
        for (i = 0; i < NCASES * 512; i = i + 1) rc = $fscanf(fd, "%h", q_mem[i]);
        $fclose(fd);
        fd = $fopen("build/k_narrow.mem", "r");
        for (i = 0; i < NCASES * 512; i = i + 1) rc = $fscanf(fd, "%h", k_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_s_raw.mem", "r");
        for (i = 0; i < NCASES * 256; i = i + 1) rc = $fscanf(fd, "%h", s_mem[i]);
        $fclose(fd);
        repeat (2) @(posedge clk);
        @(negedge clk); rst_n = 1'b1;
        for (ci = 0; ci < NCASES; ci = ci + 1) begin
            for (row = 0; row < 16; row = row + 1) begin
                for (key = 0; key < 16; key = key + 1) begin
                    for (h = 0; h < 32; h = h + 1) begin
                        in_valid = 1'b1;
                        a = q_mem[ci*512 + row*32 + h];
                        b = k_mem[ci*512 + key*32 + h];
                        @(posedge clk);
                        #1;
                        check_out;
                        @(negedge clk);
                    end
                end
            end
        end
        in_valid = 1'b0; a = {W{1'b0}}; b = {W{1'b0}};
        for (i = 0; i < 4; i = i + 1) begin
            @(posedge clk);
            #1;
            check_out;
            @(negedge clk);
        end
        assertions = assertions + 1;
        if (out_idx != TOTAL_DOTS) begin
            if (errors < 12)
                $display("FAIL: out_valid count=%0d expected=%0d", out_idx, TOTAL_DOTS);
            if (errors == 0) first_idx = TOTAL_DOTS;
            errors = errors + 1;
        end
        if (errors == 0)
            $display("PASS: dot32_4a W=%0d SUM_F=%0d SHIFT=%0d dots=%0d beats=%0d assertions=%0d errors=0",
                     W, SUM_F, SHIFT, out_idx, TOTAL_BEATS, assertions);
        else
            $display("FAIL: dot32_4a W=%0d SUM_F=%0d SHIFT=%0d dots=%0d beats=%0d assertions=%0d errors=%0d first_idx=%0d first_got=%0h first_exp=%0h",
                     W, SUM_F, SHIFT, out_idx, TOTAL_BEATS, assertions, errors,
                     first_idx, first_got, first_exp);
        $finish;
    end
endmodule

module tb_dot32_xsim_ref;
    tb_dot32_core #(.W(16), .SUM_F(16), .SHIFT(0), .NCASES(3)) u_tb();
endmodule

module tb_dot32_xsim_qkv4;
    tb_dot32_core #(.W(12), .SUM_F(8), .SHIFT(8), .NCASES(3)) u_tb();
endmodule

module tb_dot32_xsim_qkv2;
    tb_dot32_core #(.W(10), .SUM_F(4), .SHIFT(12), .NCASES(3)) u_tb();
endmodule

module tb_dot32_xsim_qkv0;
    tb_dot32_core #(.W(8), .SUM_F(0), .SHIFT(16), .NCASES(3)) u_tb();
endmodule
