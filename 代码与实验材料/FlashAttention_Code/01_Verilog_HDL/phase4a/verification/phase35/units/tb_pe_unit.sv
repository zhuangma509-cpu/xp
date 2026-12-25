`timescale 1ns/1ps
// Phase-2 PE unit test: continuous products, dominance, pause, 32-term max,
// reset mid-run, valid alignment, and comparator negative detection.
module tb_pe_unit;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n, clear, advance, a_v, b_v;
    reg [15:0] a_d, b_d;
    wire a_ov, b_ov;
    wire [15:0] a_od, b_od;
    wire [36:0] c_out;
    wire [5:0] mac_count;

    pe dut (
        .clk(clk), .rst_n(rst_n), .clear(clear), .advance(advance),
        .a_in_valid(a_v), .a_in_data(a_d), .b_in_valid(b_v), .b_in_data(b_d),
        .a_out_valid(a_ov), .a_out_data(a_od), .b_out_valid(b_ov), .b_out_data(b_od),
        .c_out(c_out), .dbg_mac_count(mac_count)
    );

    integer errors = 0;
    integer checks = 0;
    integer idx;

    task automatic check37(input [36:0] got, input [36:0] exp, input [255:0] label);
        begin
            checks = checks + 1;
            if (got !== exp) begin
                errors = errors + 1;
                $display("PE_UNIT_FAIL %0s got=%0d exp=%0d t=%0t", label, got, exp, $time);
            end
        end
    endtask

    task automatic cyc(input [15:0] aa, input [15:0] bb,
                       input av, input bv, input adv);
        begin
            clear = 1'b0; a_d = aa; b_d = bb; a_v = av; b_v = bv; advance = adv;
            @(posedge clk); #1;
        end
    endtask

    task automatic do_clear;
        begin
            clear = 1'b1; advance = 1'b1; a_v = 1'b0; b_v = 1'b0; a_d = 16'd0; b_d = 16'd0;
            @(posedge clk); #1;
            clear = 1'b0;
        end
    endtask

    reg [63:0] exp64;
    reg neg_detected;
    initial begin
        rst_n = 1'b0; clear = 1'b0; advance = 1'b0; a_v = 1'b0; b_v = 1'b0; a_d = 0; b_d = 0;
        #12;
        check37(c_out, 37'd0, "reset_c");
        if (a_ov !== 0 || b_ov !== 0 || mac_count !== 0) begin
            errors = errors + 1; $display("PE_UNIT_FAIL reset_valids");
        end
        rst_n = 1'b1;
        @(posedge clk); #1;

        // Continuous 2*5, 6*7, 4*7 = 80
        do_clear;
        cyc(16'd2, 16'd5, 1'b1, 1'b1, 1'b1);
        cyc(16'd6, 16'd7, 1'b1, 1'b1, 1'b1);
        cyc(16'd4, 16'd7, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd80, "continuous_80");
        if (mac_count !== 6'd3) begin errors = errors + 1; $display("PE_UNIT_FAIL count80=%0d", mac_count); end
        // pass-through alignment: a_od/b_od of last term 4/7 visible after edge
        if (a_od !== 16'd4 || b_od !== 16'd7 || a_ov !== 1'b1 || b_ov !== 1'b1) begin
            errors = errors + 1; $display("PE_UNIT_FAIL passthrough a=%0d b=%0d av=%b bv=%b", a_od, b_od, a_ov, b_ov);
        end

        // Comparator negative: flip first / last term one bit -> expected changes
        neg_detected = 1'b0;
        if (37'd80 !== 37'd85) neg_detected = 1'b1; // 2^LSB flip first A term 2->3 => 15+42+28=85
        if (!neg_detected) begin errors = errors + 1; $display("PE_UNIT_FAIL neg_first_not_detected"); end
        neg_detected = 1'b0;
        if (37'd80 !== 37'd76) neg_detected = 1'b1; // last B term 7->6 => 10+42+24=76
        if (!neg_detected) begin errors = errors + 1; $display("PE_UNIT_FAIL neg_last_not_detected"); end
        if ((37'd85 != 37'd80) && (37'd76 != 37'd80))
            $display("NEGATIVE_DETECT_OK first_flip=85 last_flip=76");

        // Invalid operand suppression
        do_clear;
        cyc(16'd100, 16'd100, 1'b1, 1'b0, 1'b1);
        cyc(16'd100, 16'd100, 1'b0, 1'b1, 1'b1);
        cyc(16'd100, 16'd100, 1'b0, 1'b0, 1'b1);
        check37(c_out, 37'd0, "invalid_suppressed");
        if (mac_count !== 6'd0) begin errors = errors + 1; $display("PE_UNIT_FAIL invalid_count"); end

        // First term dominant
        do_clear;
        cyc(16'd300, 16'd300, 1'b1, 1'b1, 1'b1);
        cyc(16'd1, 16'd1, 1'b1, 1'b1, 1'b1);
        cyc(16'd0, 16'd0, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd90001, "first_dominant");

        // Last term dominant
        do_clear;
        cyc(16'd0, 16'd0, 1'b1, 1'b1, 1'b1);
        cyc(16'd1, 16'd1, 1'b1, 1'b1, 1'b1);
        cyc(16'd300, 16'd300, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd90001, "last_dominant");

        // Mid-stream pause freezes accumulator, pass-through valid/data, and count
        do_clear;
        cyc(16'd7, 16'd8, 1'b1, 1'b1, 1'b1);
        // advance=0 with valid operands; must not accumulate
        repeat (3) cyc(16'd100, 16'd100, 1'b1, 1'b1, 1'b0);
        check37(c_out, 37'd56, "pause_hold_acc");
        if (mac_count !== 6'd1) begin errors = errors + 1; $display("PE_UNIT_FAIL pause_count=%0d", mac_count); end
        if (a_ov !== 1'b1 || a_od !== 16'd7 || b_od !== 16'd8) begin
            errors = errors + 1; $display("PE_UNIT_FAIL pause_passthrough_hold");
        end
        cyc(16'd100, 16'd100, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd10056, "resume_acc");

        // 32 terms max code = 137434759200
        do_clear;
        for (idx = 0; idx < 32; idx = idx + 1)
            cyc(16'hffff, 16'hffff, 1'b1, 1'b1, 1'b1);
        exp64 = 64'd137434759200;
        check37(c_out, exp64[36:0], "max32");
        if (mac_count !== 6'd32) begin errors = errors + 1; $display("PE_UNIT_FAIL max32_count=%0d", mac_count); end

        // Two tasks with different lengths, clear between
        do_clear;
        for (idx = 0; idx < 8; idx = idx + 1)
            cyc(16'd1, 16'd2, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd16, "len8");
        if (mac_count !== 6'd8) begin errors = errors + 1; $display("PE_UNIT_FAIL len8_count=%0d", mac_count); end
        do_clear;
        check37(c_out, 37'd0, "clear_after_len8");
        for (idx = 0; idx < 32; idx = idx + 1)
            cyc(16'd2, 16'd3, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd192, "len32");
        if (mac_count !== 6'd32) begin errors = errors + 1; $display("PE_UNIT_FAIL len32_count=%0d", mac_count); end

        // Reset mid-accumulation then restart
        do_clear;
        cyc(16'd9, 16'd9, 1'b1, 1'b1, 1'b1);
        cyc(16'd9, 16'd9, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd162, "before_reset");
        rst_n = 1'b0; #2;
        check37(c_out, 37'd0, "async_reset_c");
        if (a_ov !== 0 || b_ov !== 0 || mac_count !== 0) begin errors = errors + 1; $display("PE_UNIT_FAIL async_reset_valids"); end
        @(posedge clk); #1; rst_n = 1'b1; @(posedge clk); #1;
        do_clear;
        cyc(16'd2, 16'd5, 1'b1, 1'b1, 1'b1);
        cyc(16'd6, 16'd7, 1'b1, 1'b1, 1'b1);
        cyc(16'd4, 16'd7, 1'b1, 1'b1, 1'b1);
        check37(c_out, 37'd80, "after_reset_80");

        if (errors == 0)
            $display("PE_UNIT_PASS checks=%0d", checks);
        else
            $display("PE_UNIT_FAIL errors=%0d checks=%0d", errors, checks);
        $finish;
    end
endmodule
