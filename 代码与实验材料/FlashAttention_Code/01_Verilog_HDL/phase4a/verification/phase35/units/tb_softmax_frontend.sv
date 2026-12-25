`timescale 1ns/1ps
// Phase-2 online Softmax frontend file-driven testbench.
// Uses sm_s.hex (296-bit S rows), sm_p.hex (128-bit expected P), sm_meta.hex
// (reset,q,kv,row,bypass,alpha,D,m0,mnew packed 116 bits) and sm_count.hex.
`ifndef EXP_MODE
`define EXP_MODE 0
`endif
module tb_softmax_frontend;
    localparam MODE = `EXP_MODE;
    localparam MAXSM = 256;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;
    reg in_valid;
    wire in_ready;
    reg [2:0] in_row_idx;
    reg in_q_id, in_kv_id;
    reg [295:0] in_s;
    wire out_valid;
    reg out_ready;
    wire [2:0] out_row_idx;
    wire out_q_id, out_kv_id;
    wire [295:0] out_s;
    wire [36:0] out_m0, out_m_final;
    wire [15:0] out_alpha;
    wire out_bypass;
    wire [18:0] out_d_block;
    wire [127:0] out_p;

    softmax_frontend #(.EXP_MODE(MODE)) dut (
        .clk(clk), .rst_n(rst_n),
        .in_valid(in_valid), .in_ready(in_ready),
        .in_row_idx(in_row_idx), .in_q_id(in_q_id), .in_kv_id(in_kv_id), .in_s(in_s),
        .out_valid(out_valid), .out_ready(out_ready),
        .out_row_idx(out_row_idx), .out_q_id(out_q_id), .out_kv_id(out_kv_id),
        .out_s(out_s), .out_m0(out_m0), .out_m_final(out_m_final),
        .out_alpha(out_alpha), .out_bypass(out_bypass),
        .out_d_block(out_d_block), .out_p(out_p)
    );

    reg [295:0] s_mem [0:MAXSM-1];
    reg [127:0] p_mem [0:MAXSM-1];
    reg [127:0] meta_mem [0:MAXSM-1];
    reg [31:0] ctrl_mem [0:0];

    integer n, line, errors = 0, checks = 0;
    integer cyc = 0;
    integer guard;
    integer first_in_cycle, last_out_fire_cycle;
    integer in_cyc, out_cyc, fire_cyc;
    integer fd_csv;

    reg reset_b, q_v, kv_v, bypass_e;
    reg [2:0] row_e;
    reg [15:0] alpha_e;
    reg [18:0] d_e;
    reg [36:0] m0_e, mnew_e;
    reg [295:0] s_e;
    reg [127:0] p_e;
    reg [127:0] held_p;
    reg [295:0] held_s;
    reg [15:0] held_alpha;
    reg [36:0] held_m0, held_mnew;
    reg [2:0] held_row;

    task automatic fail(input [511:0] what);
        begin
            errors = errors + 1;
            if (errors < 15)
                $display("SM_FAIL mode=%0d line=%0d %0s", MODE, line, what);
        end
    endtask

    initial begin
        $readmemh("build/sm_s.hex", s_mem);
        $readmemh("build/sm_p.hex", p_mem);
        $readmemh("build/sm_meta.hex", meta_mem);
        $readmemh("build/sm_count.hex", ctrl_mem);
        n = ctrl_mem[0];
        fd_csv = $fopen("build/sm_timing.csv", "w");
        $fdisplay(fd_csv, "line,q,kv,row,input_cycle,out_valid_cycle,out_fire_cycle,alpha_cycle");
        rst_n = 1'b0; in_valid = 1'b0; out_ready = 1'b0;
        in_row_idx = 0; in_q_id = 0; in_kv_id = 0; in_s = 0;
        repeat (3) @(posedge clk);
        #1; rst_n = 1'b1;
        first_in_cycle = -1; last_out_fire_cycle = -1;
        for (line = 0; line < n; line = line + 1) begin
            reset_b = meta_mem[line][115];
            q_v = meta_mem[line][114];
            kv_v = meta_mem[line][113];
            row_e = meta_mem[line][112:110];
            bypass_e = meta_mem[line][109];
            alpha_e = meta_mem[line][108:93];
            d_e = meta_mem[line][92:74];
            m0_e = meta_mem[line][73:37];
            mnew_e = meta_mem[line][36:0];
            s_e = s_mem[line];
            p_e = p_mem[line];

            if (reset_b) begin
                @(negedge clk);
                rst_n = 1'b0; in_valid = 1'b0; out_ready = 1'b0;
                repeat (2) begin @(posedge clk); #1; @(negedge clk); end
                rst_n = 1'b1;
                #1;
                if (in_ready !== 1'b1 || out_valid !== 1'b0) fail("reset_state");
                @(posedge clk); #1;
            end
            // Wait until in_ready before presenting request
            guard = 0;
            @(negedge clk);
            while (!in_ready && guard < 2000) begin
                @(posedge clk); #1; @(negedge clk);
                guard = guard + 1;
            end
            if (!in_ready) fail("in_ready_timeout");
            in_valid = 1'b1; in_row_idx = row_e; in_q_id = q_v; in_kv_id = kv_v; in_s = s_e;
            #1;
            in_cyc = cyc;
            if (first_in_cycle < 0) first_in_cycle = cyc;
            @(posedge clk); #1; cyc = cyc + 1;
            @(negedge clk);
            in_valid = 1'b0; out_ready = 1'b0;
            // Wait for out_valid
            guard = 0;
            while (!out_valid && guard < 2000) begin
                @(posedge clk); #1; cyc = cyc + 1; @(negedge clk);
                guard = guard + 1;
            end
            if (!out_valid) fail("out_valid_timeout");
            out_cyc = cyc;
            held_p = out_p; held_s = out_s; held_alpha = out_alpha;
            held_m0 = out_m0; held_mnew = out_m_final; held_row = out_row_idx;
            // Backpressure on every 5th row: hold 2 cycles and check stability
            if ((line % 5) == 0) begin
                repeat (2) begin
                    @(posedge clk); #1; cyc = cyc + 1;
                    if (!out_valid || out_p !== held_p || out_s !== held_s ||
                        out_alpha !== held_alpha || out_m0 !== held_m0 ||
                        out_m_final !== held_mnew || out_row_idx !== held_row)
                        fail("output_not_held_under_backpressure");
                    @(negedge clk);
                end
            end
            // Compare all outputs
            checks = checks + 1;
            if (out_p !== p_e) fail("p_mismatch");
            if (out_s !== s_e) fail("s_echo_mismatch");
            if (out_row_idx !== row_e) fail("row_tag_mismatch");
            if (out_q_id !== q_v || out_kv_id !== kv_v) fail("block_tag_mismatch");
            if (out_m0 !== m0_e) fail("m0_mismatch");
            if (out_m_final !== mnew_e) fail("mfinal_mismatch");
            if (out_alpha !== alpha_e) fail("alpha_mismatch");
            if (out_bypass !== bypass_e) fail("bypass_mismatch");
            if (out_d_block !== d_e) fail("d_block_mismatch");
            if (errors > 0 && errors < 15)
                $display("SM_DETAIL mode=%0d line=%0d row=%0d kv=%0d alpha=%0d/%0d D=%0d/%0d m0=%0d/%0d mf=%0d/%0d byp=%b/%b",
                         MODE, line, row_e, kv_v, out_alpha, alpha_e, out_d_block, d_e,
                         out_m0, m0_e, out_m_final, mnew_e, out_bypass, bypass_e);
            // Accept output
            out_ready = 1'b1;
            #1;
            fire_cyc = cyc;
            last_out_fire_cycle = fire_cyc;
            @(posedge clk); #1; cyc = cyc + 1;
            @(negedge clk);
            out_ready = 1'b0;
            $fdisplay(fd_csv, "%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                      line, q_v, kv_v, row_e, in_cyc, out_cyc, fire_cyc, kv_v ? out_cyc : 0);
        end
        @(posedge clk); #1;
        if (out_valid !== 1'b0 || in_ready !== 1'b1) fail("final_idle_state");
        $fclose(fd_csv);
        if (errors == 0)
            $display("SM_PASS mode=%0d rows=%0d first_in_cycle=%0d last_out_fire_cycle=%0d",
                     MODE, n, first_in_cycle, last_out_fire_cycle);
        else
            $display("SM_FAIL mode=%0d rows=%0d errors=%0d", MODE, n, errors);
        $finish;
    end
endmodule
