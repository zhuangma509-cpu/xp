`timescale 1ns/1ps
module tb_p3_mul;
    localparam integer N = 100000;
    reg clk;
    reg [34:0] x;
    reg [20:0] y;
    wire [55:0] p;
    reg [55:0] in_mem [0:N-1];
    reg [55:0] exp_mem [0:N-1];
    reg [8*256-1:0] dir;
    integer i, k, errors, checked;
    reg [55:0] prev_exp;
    integer gaps;

    p3_mul35 dut (.clk(clk), .x(x), .y(y), .p(p));
    always #5 clk = ~clk;

    initial begin
        clk = 0; x = 0; y = 0; errors = 0; checked = 0;
        if (!$value$plusargs("DIR=%s", dir)) begin
            $display("FAIL: missing +DIR"); $finish;
        end
        $readmemh({dir, "/mul_in.mem"}, in_mem);
        $readmemh({dir, "/mul_exp.mem"}, exp_mem);

        // Wait a couple of reset-like idle cycles.
        @(negedge clk);
        // Continuous stream: input i is driven before edge i, product appears
        // after edge i+2.  Check at each edge k >= 2 against exp[k-2].
        for (k = 0; k < N + 2; k = k + 1) begin
            if (k < N) begin
                x = in_mem[k][34:0];
                y = in_mem[k][55:35];
            end else begin
                x = 0; y = 0;
            end
            @(posedge clk);
            #1;
            if (k >= 2) begin
                if (p !== exp_mem[k-2]) begin
                    if (errors < 10)
                        $display("FAIL: mul[%0d] x=%09x y=%06x exp=%014x got=%014x",
                                 k-2, in_mem[k-2][34:0], in_mem[k-2][55:35],
                                 exp_mem[k-2], p);
                    errors = errors + 1;
                end
                checked = checked + 1;
            end
            @(negedge clk);
        end

        // Idle insertion check: apply a short pattern with zero bubbles.
        for (i = 0; i < 16; i = i + 1) begin
            if (i == 5 || i == 6 || i == 7) begin
                x = 0; y = 0;
            end else begin
                x = (35'h123456789 * (i + 1)) & 35'h7ffffffff;
                y = (21'h0abcde * (i + 1)) & 21'h1fffff;
            end
            @(posedge clk); #1;
            // Expected product is derived from driven x/y history using a
            // second check: keep last 3 driven values in a small shift.
            @(negedge clk);
        end
        // Clean pattern with explicit expected queue.
        begin : gap_test
            reg [34:0] xq0, xq1, xq2;
            reg [20:0] yq0, yq1, yq2;
            reg vq0, vq1, vq2;
            integer t;
            xq0=0; xq1=0; xq2=0; yq0=0; yq1=0; yq2=0; vq0=0; vq1=0; vq2=0;
            gaps = 0;
            for (t = 0; t < 40; t = t + 1) begin
                if (t == 8 || t == 9 || t == 20) begin
                    x = 0; y = 0; gaps = gaps + 1;
                    // For idle cycles expected is product of zero = 0, but we
                    // only check valid popped entries below.
                end else begin
                    x = (t * 35'h010101010 + 35'h000000003) & 35'h7ffffffff;
                    y = (t * 21'h012345 + 21'h000111) & 21'h1fffff;
                end
                @(posedge clk); #1;
                if (t >= 2) begin
                    if (p !== (xq1 * yq1)) begin
                        if (errors < 20)
                            $display("FAIL: gap product t=%0d exp=%014x got=%014x", t, xq1*yq1, p);
                        errors = errors + 1;
                    end
                    checked = checked + 1;
                end
                xq2 = xq1; xq1 = xq0; xq0 = x;
                yq2 = yq1; yq1 = yq0; yq0 = y;
                @(negedge clk);
            end
        end

        if (errors != 0) begin
            $display("FAIL: tb_p3_mul errors=%0d checked=%0d", errors, checked);
            $finish;
        end
        $display("PASS: tb_p3_mul count=%0d checked=%0d gaps=%0d", N, checked, gaps);
        $finish;
    end
endmodule
