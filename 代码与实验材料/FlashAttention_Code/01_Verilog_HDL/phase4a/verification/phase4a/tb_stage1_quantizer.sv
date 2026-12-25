`timescale 1ns/1ps
// Phase 4A joint stage-1: three real registered quantizer4a instances process
// the 512 raw Q/K/V words of one case and write RTL backfill memory images.
// The expected files are produced independently by the exact integer model.
module tb_stage1_quantizer_core #(
    parameter integer IQ = 8, parameter integer FQ = 8,
    parameter integer IK = 8, parameter integer FK = 8,
    parameter integer IV = 8, parameter integer FV = 8,
    parameter integer TAG_ID = 0
);
    localparam integer NWORD = 512;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;
    reg valid_in;
    reg [15:0] q_raw, k_raw, v_raw;

    wire q_vout, k_vout, v_vout;
    wire [7+FQ:0] q_narrow;
    wire [7+FK:0] k_narrow;
    wire [7+FV:0] v_narrow;
    wire [15:0] q_bf, k_bf, v_bf;
    wire q_sat, k_sat, v_sat;

    quantizer4a_reg #(.SRC_I(8), .SRC_F(8), .DST_I(IQ), .DST_F(FQ), .RNE(1)) u_q (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(q_raw),
        .valid_out(q_vout), .narrow(q_narrow), .backfill(q_bf), .sat(q_sat));
    quantizer4a_reg #(.SRC_I(8), .SRC_F(8), .DST_I(IK), .DST_F(FK), .RNE(1)) u_k (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(k_raw),
        .valid_out(k_vout), .narrow(k_narrow), .backfill(k_bf), .sat(k_sat));
    quantizer4a_reg #(.SRC_I(8), .SRC_F(8), .DST_I(IV), .DST_F(FV), .RNE(1)) u_v (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(v_raw),
        .valid_out(v_vout), .narrow(v_narrow), .backfill(v_bf), .sat(v_sat));

    reg [15:0] qraw_mem [0:NWORD-1];
    reg [15:0] kraw_mem [0:NWORD-1];
    reg [15:0] vraw_mem [0:NWORD-1];
    reg [15:0] eqn_mem [0:NWORD-1], eqb_mem [0:NWORD-1], eqs_mem [0:NWORD-1];
    reg [15:0] ekn_mem [0:NWORD-1], ekb_mem [0:NWORD-1], eks_mem [0:NWORD-1];
    reg [15:0] evn_mem [0:NWORD-1], evb_mem [0:NWORD-1], evs_mem [0:NWORD-1];

    integer i, fd, rc, errors, assertions, first_idx, first_kind;
    integer q_sat_count, k_sat_count, v_sat_count;
    integer fd_q, fd_k, fd_v, fd_s;

    task check_word;
        input integer idx;
        begin
            assertions = assertions + 10;
            if (q_vout !== 1'b1 || k_vout !== 1'b1 || v_vout !== 1'b1) begin
                if (errors < 12)
                    $display("FAIL: idx=%0d valid_out q=%0b k=%0b v=%0b", idx, q_vout, k_vout, v_vout);
                if (errors == 0) begin first_idx = idx; first_kind = 1; end
                errors = errors + 1;
            end
            if (q_narrow !== eqn_mem[idx]) begin
                if (errors < 12) $display("FAIL: idx=%0d q_narrow got=%0h exp=%0h", idx, q_narrow, eqn_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 2; end
                errors = errors + 1;
            end
            if (q_bf !== eqb_mem[idx]) begin
                if (errors < 12) $display("FAIL: idx=%0d q_bf got=%0h exp=%0h", idx, q_bf, eqb_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 3; end
                errors = errors + 1;
            end
            if (q_sat !== eqs_mem[idx][0]) begin
                if (errors < 12) $display("FAIL: idx=%0d q_sat got=%0b exp=%0b", idx, q_sat, eqs_mem[idx][0]);
                if (errors == 0) begin first_idx = idx; first_kind = 4; end
                errors = errors + 1;
            end
            if (k_narrow !== ekn_mem[idx]) begin
                if (errors < 12) $display("FAIL: idx=%0d k_narrow got=%0h exp=%0h", idx, k_narrow, ekn_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 5; end
                errors = errors + 1;
            end
            if (k_bf !== ekb_mem[idx]) begin
                if (errors < 12) $display("FAIL: idx=%0d k_bf got=%0h exp=%0h", idx, k_bf, ekb_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 6; end
                errors = errors + 1;
            end
            if (k_sat !== eks_mem[idx][0]) begin
                if (errors < 12) $display("FAIL: idx=%0d k_sat got=%0b exp=%0b", idx, k_sat, eks_mem[idx][0]);
                if (errors == 0) begin first_idx = idx; first_kind = 7; end
                errors = errors + 1;
            end
            if (v_narrow !== evn_mem[idx]) begin
                if (errors < 12) $display("FAIL: idx=%0d v_narrow got=%0h exp=%0h", idx, v_narrow, evn_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 8; end
                errors = errors + 1;
            end
            if (v_bf !== evb_mem[idx]) begin
                if (errors < 12) $display("FAIL: idx=%0d v_bf got=%0h exp=%0h", idx, v_bf, evb_mem[idx]);
                if (errors == 0) begin first_idx = idx; first_kind = 9; end
                errors = errors + 1;
            end
            if (v_sat !== evs_mem[idx][0]) begin
                if (errors < 12) $display("FAIL: idx=%0d v_sat got=%0b exp=%0b", idx, v_sat, evs_mem[idx][0]);
                if (errors == 0) begin first_idx = idx; first_kind = 10; end
                errors = errors + 1;
            end
        end
    endtask

    initial begin
        rst_n = 0; valid_in = 0; q_raw = 0; k_raw = 0; v_raw = 0;
        errors = 0; assertions = 0; first_idx = -1; first_kind = 0;
        q_sat_count = 0; k_sat_count = 0; v_sat_count = 0;
        fd = $fopen("build/q_raw.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", qraw_mem[i]);
        $fclose(fd);
        fd = $fopen("build/k_raw.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", kraw_mem[i]);
        $fclose(fd);
        fd = $fopen("build/v_raw.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", vraw_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_q_narrow.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", eqn_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_q_bf.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", eqb_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_q_sat.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", eqs_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_k_narrow.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", ekn_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_k_bf.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", ekb_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_k_sat.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", eks_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_v_narrow.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", evn_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_v_bf.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", evb_mem[i]);
        $fclose(fd);
        fd = $fopen("build/exp_v_sat.mem", "r");
        for (i = 0; i < NWORD; i = i + 1) rc = $fscanf(fd, "%h", evs_mem[i]);
        $fclose(fd);
        fd_q = $fopen("build/q_quant.mem", "w");
        fd_k = $fopen("build/k_quant.mem", "w");
        fd_v = $fopen("build/v_quant.mem", "w");
        if (fd_q == 0 || fd_k == 0 || fd_v == 0) begin
            $display("FAIL: cannot open stage1 output memory files");
            $finish;
        end
        repeat (2) @(posedge clk);
        #1;
        assertions = assertions + 1;
        if (q_vout !== 1'b0 || k_vout !== 1'b0 || v_vout !== 1'b0) begin
            $display("FAIL: reset valid outputs not clear");
            errors = errors + 1;
        end
        @(negedge clk); rst_n = 1'b1; valid_in = 1'b0; q_raw = 0; k_raw = 0; v_raw = 0;
        for (i = 0; i < NWORD; i = i + 1) begin
            @(negedge clk);
            valid_in = 1'b1;
            q_raw = qraw_mem[i]; k_raw = kraw_mem[i]; v_raw = vraw_mem[i];
            @(posedge clk);
            #1;
            check_word(i);
            $fwrite(fd_q, "%04x\n", q_bf);
            $fwrite(fd_k, "%04x\n", k_bf);
            $fwrite(fd_v, "%04x\n", v_bf);
            q_sat_count = q_sat_count + q_sat;
            k_sat_count = k_sat_count + k_sat;
            v_sat_count = v_sat_count + v_sat;
        end
        @(negedge clk); valid_in = 1'b0; q_raw = 0; k_raw = 0; v_raw = 0;
        @(posedge clk);
        #1;
        assertions = assertions + 1;
        if (q_vout !== 1'b0 || k_vout !== 1'b0 || v_vout !== 1'b0) begin
            if (errors < 12) $display("FAIL: final bubble valid outputs not clear");
            if (errors == 0) begin first_idx = NWORD; first_kind = 11; end
            errors = errors + 1;
        end
        $fclose(fd_q); $fclose(fd_k); $fclose(fd_v);
        fd_s = $fopen("build/sats.txt", "w");
        $fwrite(fd_s, "q_sat=%0d\nk_sat=%0d\nv_sat=%0d\nwords=512\n", q_sat_count, k_sat_count, v_sat_count);
        $fclose(fd_s);
        if (errors == 0)
            $display("PASS: stage1 id=%0d words=%0d assertions=%0d errors=0 q_sat=%0d k_sat=%0d v_sat=%0d",
                     TAG_ID, NWORD, assertions, q_sat_count, k_sat_count, v_sat_count);
        else
            $display("FAIL: stage1 id=%0d words=%0d assertions=%0d errors=%0d first_idx=%0d first_kind=%0d",
                     TAG_ID, NWORD, assertions, errors, first_idx, first_kind);
        $finish;
    end
endmodule

module tb_stage1_ref;   tb_stage1_quantizer_core #(.IQ(8),.FQ(8),.IK(8),.FK(8),.IV(8),.FV(8),.TAG_ID(0)) u(); endmodule
module tb_stage1_qkv4;  tb_stage1_quantizer_core #(.IQ(8),.FQ(4),.IK(8),.FK(4),.IV(8),.FV(4),.TAG_ID(1)) u(); endmodule
module tb_stage1_qkv0;  tb_stage1_quantizer_core #(.IQ(8),.FQ(0),.IK(8),.FK(0),.IV(8),.FV(0),.TAG_ID(2)) u(); endmodule
module tb_stage1_k6;    tb_stage1_quantizer_core #(.IQ(8),.FQ(8),.IK(8),.FK(6),.IV(8),.FV(8),.TAG_ID(3)) u(); endmodule
module tb_stage1_range2; tb_stage1_quantizer_core #(.IQ(2),.FQ(6),.IK(2),.FK(6),.IV(2),.FV(6),.TAG_ID(4)) u(); endmodule
module tb_stage1_mix660; tb_stage1_quantizer_core #(.IQ(8),.FQ(6),.IK(8),.FK(6),.IV(8),.FV(0),.TAG_ID(5)) u(); endmodule
module tb_stage1_mix228; tb_stage1_quantizer_core #(.IQ(8),.FQ(2),.IK(8),.FK(2),.IV(8),.FV(8),.TAG_ID(6)) u(); endmodule
