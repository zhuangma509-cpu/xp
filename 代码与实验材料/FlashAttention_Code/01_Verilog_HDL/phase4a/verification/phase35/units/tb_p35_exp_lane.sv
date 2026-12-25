`timescale 1ns/1ps
// Exhaustive single-lane comparison: new four-stage opt_exp_lane versus the
// retained combinational Phase-2 exp_lane_{lut,base2}, including CE stalls.
module tb_p35_exp_lane;
    reg clk = 0;
    always #5 clk = ~clk;
    reg ce;
    reg [36:0] d;
    wire [15:0] z0, z1;
    wire [15:0] ref0, ref1;

    reg [36:0] p0, p1, p2, p3;
    exp_lane_lut   old_lut  (.d_raw(p3), .exp_raw(ref0));
    exp_lane_base2 old_base2(.d_raw(p3), .exp_raw(ref1));
    opt_exp_lane #(.E(0)) new_lut  (.clk(clk), .ce(ce), .d(d), .z(z0));
    opt_exp_lane #(.E(1)) new_b2   (.clk(clk), .ce(ce), .d(d), .z(z1));

    reg v0, v1, v2, v3;
    integer i, n, ncmp, errors, stalls, drains;
    integer seed;
    reg [36:0] cur;
    reg [15:0] held0, held1;
    reg prev_ce;
    reg have_hold;

    task step_ce;
        input [36:0] din;
        input c;
        begin
            @(negedge clk);
            d = din;
            ce = c;
            @(posedge clk);
            #1;
            if (c) begin
                // shift modeled 4-stage pipeline
                p3 = p2; p2 = p1; p1 = p0; p0 = din;
                v3 = v2; v2 = v1; v1 = v0; v0 = 1'b1;
                #1;
                if (v3) begin
                    ncmp = ncmp + 1;
                    if (z0 !== ref0 || z1 !== ref1) begin
                        if (errors < 10)
                            $display("FAIL: d=%0d new=(%04x,%04x) old=(%04x,%04x) i=%0d",
                                     p3, z0, z1, ref0, ref1, i);
                        errors = errors + 1;
                    end
                end
            end else begin
                stalls = stalls + 1;
                if (have_hold && (z0 !== held0 || z1 !== held1)) begin
                    if (errors < 10)
                        $display("FAIL: CE stall changed output new=(%04x,%04x) held=(%04x,%04x)",
                                 z0, z1, held0, held1);
                    errors = errors + 1;
                end
            end
            held0 = z0; held1 = z1; have_hold = 1; prev_ce = c;
        end
    endtask

    function [36:0] lfsr_next;
        input [36:0] x;
        begin
            lfsr_next = {x[35:0], x[36] ^ x[21] ^ x[1] ^ x[0]};
        end
    endfunction

    initial begin
        ce = 0; d = 0; p0 = 0; p1 = 0; p2 = 0; p3 = 0;
        v0 = 0; v1 = 0; v2 = 0; v3 = 0; ncmp = 0; errors = 0; stalls = 0;
        drains = 0; have_hold = 0; seed = 37;
        // Exhaustive d = 0 .. 1048576 inclusive (includes 524288 endpoint).
        for (i = 0; i <= 1048576; i = i + 1) begin
            if ((i % 37) == 2) begin
                // Hold CE low for one cycle with a changing input; output must hold.
                step_ce(i, 1'b0);
            end
            step_ce(i, 1'b1);
        end
        // Endpoint/high-bit values: 2^37-1, one below/above thresholds, ties.
        step_ce(37'h1FFFFFFFFF, 1'b1);
        step_ce(37'd524287, 1'b1);
        step_ce(37'd524288, 1'b1);
        step_ce(37'd524289, 1'b1);
        step_ce(37'd1048575, 1'b1);
        step_ce(37'd1048576, 1'b1);
        step_ce(37'd1048577, 1'b1);
        // Deterministic pseudo-random high-bit patterns.
        cur = 37'h1555555555;
        for (n = 0; n < 256; n = n + 1) begin
            cur = lfsr_next(cur);
            if ((n % 5) == 0) step_ce(cur, 1'b0);
            step_ce(cur, 1'b1);
            step_ce(cur | (37'd1 << (n % 37)), 1'b1);
        end
        // Drain final stage with four accepted zero inputs; still checked.
        for (drains = 0; drains < 4; drains = drains + 1)
            step_ce(37'd0, 1'b1);
        // A few stall cycles at the end.
        for (n = 0; n < 4; n = n + 1) step_ce(37'd0, 1'b0);
        if (errors == 0)
            $display("PASS: opt_exp_lane exhaustive both modes comparisons=%0d stalls=%0d errors=0", ncmp, stalls);
        else
            $display("FAIL: opt_exp_lane comparisons=%0d stalls=%0d errors=%0d", ncmp, stalls, errors);
        $finish;
    end
endmodule
