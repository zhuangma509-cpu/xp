`timescale 1ns/1ps
// Phase 4A quantizer unit testbench (combinational core + registered wrapper).
// Reads build/x.mem, build/exp_narrow.mem, build/exp_backfill.mem,
// build/exp_sat.mem and build/nvec.txt. Prints PASS/FAIL with assertion count
// and first difference.
module tb_quant_core #(
    parameter integer SRC_I = 8,
    parameter integer SRC_F = 8,
    parameter integer DST_I = 8,
    parameter integer DST_F = 4,
    parameter integer RNE   = 1,
    parameter integer TAG_ID = 0
);
    localparam integer SW = SRC_I + SRC_F;
    localparam integer NW = DST_I + DST_F;
    localparam integer MAXV = 65600;

    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;
    reg valid_in;
    reg [SW-1:0] x;
    wire [NW-1:0] narrow_c;
    wire [SW-1:0] backfill_c;
    wire sat_c;
    wire valid_out;
    wire [NW-1:0] narrow_r;
    wire [SW-1:0] backfill_r;
    wire sat_r;

    quantizer4a #(.SRC_I(SRC_I), .SRC_F(SRC_F), .DST_I(DST_I), .DST_F(DST_F), .RNE(RNE))
        u_comb (.x(x), .narrow(narrow_c), .backfill(backfill_c), .sat(sat_c));
    quantizer4a_reg #(.SRC_I(SRC_I), .SRC_F(SRC_F), .DST_I(DST_I), .DST_F(DST_F), .RNE(RNE))
        u_reg (.clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(x),
               .valid_out(valid_out), .narrow(narrow_r), .backfill(backfill_r), .sat(sat_r));

    reg [SW-1:0] x_mem [0:MAXV-1];
    reg [NW-1:0] en_mem [0:MAXV-1];
    reg [SW-1:0] eb_mem [0:MAXV-1];
    reg          es_mem [0:MAXV-1];
    integer i, nvec, fd, rc, errors, assertions, first_idx;
    reg [15:0] first_kind;

    task chk_comb;
        input integer idx;
        begin
            assertions = assertions + 3;
            if (narrow_c !== en_mem[idx]) begin
                if (errors < 12)
                    $display("FAIL: idx=%0d stage=comb narrow got=%0h exp=%0h", idx, narrow_c, en_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 1; end
                errors = errors + 1;
            end
            if (backfill_c !== eb_mem[idx]) begin
                if (errors < 12)
                    $display("FAIL: idx=%0d stage=comb backfill got=%0h exp=%0h", idx, backfill_c, eb_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 2; end
                errors = errors + 1;
            end
            if (sat_c !== es_mem[idx]) begin
                if (errors < 12)
                    $display("FAIL: idx=%0d stage=comb sat got=%0b exp=%0b", idx, sat_c, es_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 3; end
                errors = errors + 1;
            end
        end
    endtask

    task chk_reg;
        input integer idx;
        input exp_valid;
        begin
            assertions = assertions + 4;
            if (valid_out !== exp_valid) begin
                if (errors < 12)
                    $display("FAIL: idx=%0d stage=reg valid got=%0b exp=%0b", idx, valid_out, exp_valid);
                if (errors == 0) begin first_idx = idx; first_kind = 4; end
                errors = errors + 1;
            end
            if (exp_valid) begin
                if (narrow_r !== en_mem[idx]) begin
                    if (errors < 12)
                        $display("FAIL: idx=%0d stage=reg narrow got=%0h exp=%0h", idx, narrow_r, en_mem[idx]);
                    if (errors == 0) begin first_idx = idx; first_kind = 5; end
                    errors = errors + 1;
                end
                if (backfill_r !== eb_mem[idx]) begin
                    if (errors < 12)
                        $display("FAIL: idx=%0d stage=reg backfill got=%0h exp=%0h", idx, backfill_r, eb_mem[idx]);
                    if (errors == 0) begin first_idx = idx; first_kind = 6; end
                    errors = errors + 1;
                end
                if (sat_r !== es_mem[idx]) begin
                    if (errors < 12)
                        $display("FAIL: idx=%0d stage=reg sat got=%0b exp=%0b", idx, sat_r, es_mem[idx]);
                    if (errors == 0) begin first_idx = idx; first_kind = 7; end
                    errors = errors + 1;
                end
            end
        end
    endtask

    initial begin
        rst_n = 0; valid_in = 0; x = {SW{1'b0}};
        errors = 0; assertions = 0; first_idx = -1; first_kind = 0;
        fd = $fopen("build/nvec.txt", "r");
        rc = $fscanf(fd, "%d", nvec);
        $fclose(fd);
        fd = $fopen("build/x.mem", "r");
        for (i = 0; i < nvec; i = i + 1) rc = $fscanf(fd, "%h", x_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_narrow.mem", "r");
        for (i = 0; i < nvec; i = i + 1) rc = $fscanf(fd, "%h", en_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_backfill.mem", "r");
        for (i = 0; i < nvec; i = i + 1) rc = $fscanf(fd, "%h", eb_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_sat.mem", "r");
        for (i = 0; i < nvec; i = i + 1) rc = $fscanf(fd, "%h", es_mem[i]);
        $fclose(fd);
        repeat (2) @(posedge clk);
        #1;
        if (valid_out !== 1'b0) begin
            $display("FAIL: reset valid_out=%0b", valid_out);
            errors = errors + 1;
        end
        @(negedge clk); rst_n = 1; valid_in = 0; x = {SW{1'b0}};
        #1;
        assertions = assertions + 1;
        if (valid_out !== 1'b0) begin
            if (errors < 12) $display("FAIL: bubble valid_out=%0b", valid_out);
            if (errors == 0) begin first_idx = -1; first_kind = 10; end
            errors = errors + 1;
        end
        @(posedge clk); #1;
        assertions = assertions + 1;
        if (valid_out !== 1'b0) begin
            if (errors < 12) $display("FAIL: initial bubble valid_out=%0b", valid_out);
            if (errors == 0) begin first_idx = -1; first_kind = 11; end
            errors = errors + 1;
        end
        for (i = 0; i < nvec; i = i + 1) begin
            @(negedge clk);
            x = x_mem[i]; valid_in = 1'b1;
            #1;
            chk_comb(i);
            @(posedge clk);
            #1;
            chk_reg(i, 1'b1);
        end
        // Final bubble: valid_out drops, data registers hold the last value.
        @(negedge clk); valid_in = 1'b0; x = {SW{1'b0}};
        @(posedge clk); #1;
        chk_reg(nvec - 1, 1'b0);
        if (valid_out !== 1'b0) begin
            if (errors < 12) $display("FAIL: final valid_out should be 0");
            if (errors == 0) begin first_idx = nvec - 1; first_kind = 12; end
            errors = errors + 1;
        end
        assertions = assertions + 1;
        if (narrow_r !== en_mem[nvec-1] || backfill_r !== eb_mem[nvec-1] || sat_r !== es_mem[nvec-1]) begin
            if (errors < 12) $display("FAIL: final hold mismatch");
            if (errors == 0) begin first_idx = nvec - 1; first_kind = 13; end
            errors = errors + 1;
        end
        assertions = assertions + 1;
        if (errors == 0)
            $display("PASS: quantizer id=%0d vectors=%0d assertions=%0d errors=0", TAG_ID, nvec, assertions);
        else
            $display("FAIL: quantizer id=%0d vectors=%0d assertions=%0d errors=%0d first_idx=%0d first_kind=%0d",
                     TAG_ID, nvec, assertions, errors, first_idx, first_kind);
        $finish;
    end
endmodule

module tb_quant_qkv8_4_rne;
    tb_quant_core #(.SRC_I(8), .SRC_F(8), .DST_I(8), .DST_F(4), .RNE(1), .TAG_ID(2)) u_tb();
endmodule

module tb_quant_qkv2_6_rne;
    tb_quant_core #(.SRC_I(8), .SRC_F(8), .DST_I(2), .DST_F(6), .RNE(1), .TAG_ID(5)) u_tb();
endmodule

module tb_quant_p7_rne;
    tb_quant_core #(.SRC_I(1), .SRC_F(15), .DST_I(1), .DST_F(7), .RNE(1), .TAG_ID(12)) u_tb();
endmodule

module tb_quant_guard_d4;
    tb_quant_core #(.SRC_I(5), .SRC_F(16), .DST_I(4), .DST_F(16), .RNE(1), .TAG_ID(26)) u_tb();
endmodule
