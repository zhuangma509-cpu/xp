`timescale 1ns/1ps
// Direct block-softmax unit test: eight distinct lanes per batch, block tags,
// alpha/P batches, output backpressure hold, CE stalls, and reset between groups.
`ifndef P35_SM_E
`define P35_SM_E 0
`endif
module tb_p35_opt_sm;
    localparam integer E = `P35_SM_E;
    localparam integer MAXROWS = 128;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst_n;
    reg capture;
    reg [2:0] cr;
    reg [295:0] scores;
    reg start;
    reg kv, qb;
    wire ready;
    wire [2:0] rd;
    wire [295:0] sd;
    wire valid;
    reg accept;
    wire [2:0] row;
    wire qtag, ktag;
    wire [36:0] old, fin;
    wire [15:0] alpha;
    wire bypass;
    wire [18:0] denom;
    wire [127:0] weights;
    wire [15:0] dbg_go, dbg_exp, dbg_alpha, dbg_p, dbg_valid;

    reg [295:0] sm_scores [0:MAXROWS-1];
    reg [255:0] sm_exp [0:MAXROWS-1];
    reg [7:0] sm_ctrl [0:15];
    reg [31:0] sm_nblocks [0:0];
    integer cur_block;
    assign sd = sm_scores[cur_block*8 + rd];

    opt_sm #(.E(E)) dut (
        .clk(clk), .rst_n(rst_n), .capture(capture), .cr(cr), .scores(scores),
        .start(start), .kv(kv), .qb(qb), .ready(ready), .rd(rd), .sd(sd),
        .valid(valid), .accept(accept), .row(row), .qtag(qtag), .ktag(ktag),
        .old(old), .fin(fin), .alpha(alpha), .bypass(bypass), .denom(denom),
        .weights(weights), .dbg_go_count(dbg_go), .dbg_exp_batches(dbg_exp),
        .dbg_alpha_batches(dbg_alpha), .dbg_p_batches(dbg_p),
        .dbg_valid_batches(dbg_valid)
    );

    integer nb, b, r, got, guard, errors, checks, stall_cycles;
    integer exp_go, exp_exp, exp_alpha, exp_p, exp_valid;
    reg b_rst, b_qb, b_kv;
    reg [288:0] expb;
    reg [2:0] e_row;
    reg [36:0] e_old, e_fin;
    reg [15:0] e_alpha;
    reg e_bypass;
    reg [18:0] e_denom;
    reg [127:0] e_weights;
    reg [127:0] saved_weights;
    reg [36:0] saved_old, saved_fin;
    reg [15:0] saved_alpha;
    reg [18:0] saved_denom;
    reg [2:0] saved_row;
    reg saved_bypass, saved_qb, saved_kv;
    reg stall_active;
    integer stall_left;
    integer stall_want;
    integer first_stall_cycles, mid_stall_cycles, last_stall_cycles;
    integer alpha_batches_run;

    task fail;
        input [511:0] what;
        begin
            errors = errors + 1;
            if (errors < 20)
                $display("SM_UNIT_FAIL block=%0d row=%0d %0s", b, got, what);
        end
    endtask

    task save_outputs;
        begin
            saved_row = row; saved_qb = qtag; saved_kv = ktag;
            saved_old = old; saved_fin = fin; saved_alpha = alpha;
            saved_bypass = bypass; saved_denom = denom; saved_weights = weights;
        end
    endtask

    task check_hold;
        begin
            if (valid !== 1'b1 || row !== saved_row || qtag !== saved_qb || ktag !== saved_kv ||
                old !== saved_old || fin !== saved_fin || alpha !== saved_alpha ||
                bypass !== saved_bypass || denom !== saved_denom || weights !== saved_weights)
                fail("output changed during backpressure stall");
        end
    endtask

    function integer stall_for;
        input integer g;
        input integer blk;
        begin
            if (g == 0 && ((blk % 2) == 0)) stall_for = 2;
            else if (g == 3) stall_for = 1;
            else if (g == 7 && ((blk % 3) == 0)) stall_for = 3;
            else stall_for = 0;
        end
    endfunction

    initial begin
        capture = 0; cr = 0; scores = 0; start = 0; kv = 0; qb = 0;
        accept = 0; rst_n = 0; cur_block = 0;
        errors = 0; checks = 0; stall_cycles = 0;
        first_stall_cycles = 0; mid_stall_cycles = 0; last_stall_cycles = 0;
        alpha_batches_run = 0; stall_active = 0; stall_left = 0;
        $readmemh("build/sm_scores.hex", sm_scores);
        $readmemh("build/sm_exp.hex", sm_exp);
        $readmemh("build/sm_ctrl.hex", sm_ctrl);
        $readmemh("build/sm_nblocks.hex", sm_nblocks);
        nb = sm_nblocks[0];
        exp_go = 0; exp_exp = 0; exp_alpha = 0; exp_p = 0; exp_valid = 0;
        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);
        if (valid !== 1'b0 || ready !== 1'b0) fail("invalid idle state after reset");
        for (b = 0; b < nb; b = b + 1) begin
            b_rst = (sm_ctrl[b] >> 2) & 1'b1;
            b_qb  = (sm_ctrl[b] >> 1) & 1'b1;
            b_kv  = sm_ctrl[b] & 1'b1;
            if (b_rst) begin
                @(negedge clk); rst_n = 1'b0;
                repeat (3) @(negedge clk);
                if (valid !== 1'b0 || ready !== 1'b0) fail("valid/ready not cleared by reset");
                rst_n = 1'b1;
                exp_go = 0; exp_exp = 0; exp_alpha = 0; exp_p = 0; exp_valid = 0;
                repeat (2) @(negedge clk);
            end
            cur_block = b;
            qb = b_qb; kv = b_kv;
            for (r = 0; r < 8; r = r + 1) begin
                capture = 1'b1; cr = r[2:0]; scores = sm_scores[b*8 + r];
                @(negedge clk);
                capture = 1'b0;
                if (((b + r) % 3) == 1) @(negedge clk);
            end
            guard = 0;
            while (ready !== 1'b1 && guard < 30) begin
                @(negedge clk); guard = guard + 1;
            end
            if (ready !== 1'b1) fail("ready timeout after 8 captures");
            start = 1'b1;
            @(negedge clk);
            start = 1'b0;
            if (b_kv) begin exp_alpha = exp_alpha + 1; alpha_batches_run = alpha_batches_run + 1; end
            exp_go = exp_go + 1;
            exp_exp = exp_exp + 8 + (b_kv ? 1 : 0);
            exp_p = exp_p + 8;
            got = 0; guard = 0; stall_active = 0; stall_left = 0;
            while (got < 8 && guard < 500) begin
                @(negedge clk);
                guard = guard + 1;
                if (valid !== 1'b1) begin
                    if (stall_active) fail("valid dropped during stall");
                    accept = 1'b0;
                    @(posedge clk);
                end else if (stall_active) begin
                    check_hold;
                    if (stall_left > 0) begin
                        accept = 1'b0;
                        stall_left = stall_left - 1;
                        stall_cycles = stall_cycles + 1;
                        if (got == 0) first_stall_cycles = first_stall_cycles + 1;
                        else if (got == 3) mid_stall_cycles = mid_stall_cycles + 1;
                        else last_stall_cycles = last_stall_cycles + 1;
                        @(posedge clk);
                    end else begin
                        accept = 1'b1;
                        @(posedge clk);
                        expb = sm_exp[b*8 + got];
                        e_weights = expb[127:0]; e_denom = expb[146:128];
                        e_bypass = expb[147]; e_alpha = expb[163:148];
                        e_fin = expb[200:164]; e_old = expb[237:201];
                        e_row = expb[240:238];
                        checks = checks + 1;
                        if (saved_row !== e_row || saved_row !== got[2:0] ||
                            saved_qb !== b_qb || saved_kv !== b_kv ||
                            saved_old !== e_old || saved_fin !== e_fin ||
                            saved_alpha !== e_alpha || saved_bypass !== e_bypass ||
                            saved_denom !== e_denom || saved_weights !== e_weights) begin
                            fail("row output mismatch");
                            if (errors < 20)
                                $display("  exp row=%0d old=%09x fin=%09x alpha=%04x byp=%0d d=%05x P=%032x",
                                    e_row, e_old, e_fin, e_alpha, e_bypass, e_denom, e_weights);
                            if (errors < 20)
                                $display("  got row=%0d old=%09x fin=%09x alpha=%04x byp=%0d d=%05x P=%032x",
                                    saved_row, saved_old, saved_fin, saved_alpha, saved_bypass, saved_denom, saved_weights);
                        end
                        got = got + 1; exp_valid = exp_valid + 1; stall_active = 0;
                    end
                end else begin
                    save_outputs;
                    stall_want = stall_for(got, b);
                    if (stall_want > 0) begin
                        stall_active = 1'b1;
                        accept = 1'b0;
                        stall_left = stall_want - 1;
                        stall_cycles = stall_cycles + 1;
                        if (got == 0) first_stall_cycles = first_stall_cycles + 1;
                        else if (got == 3) mid_stall_cycles = mid_stall_cycles + 1;
                        else last_stall_cycles = last_stall_cycles + 1;
                        @(posedge clk);
                    end else begin
                        accept = 1'b1;
                        @(posedge clk);
                        expb = sm_exp[b*8 + got];
                        e_weights = expb[127:0]; e_denom = expb[146:128];
                        e_bypass = expb[147]; e_alpha = expb[163:148];
                        e_fin = expb[200:164]; e_old = expb[237:201];
                        e_row = expb[240:238];
                        checks = checks + 1;
                        if (saved_row !== e_row || saved_row !== got[2:0] ||
                            saved_qb !== b_qb || saved_kv !== b_kv ||
                            saved_old !== e_old || saved_fin !== e_fin ||
                            saved_alpha !== e_alpha || saved_bypass !== e_bypass ||
                            saved_denom !== e_denom || saved_weights !== e_weights) begin
                            fail("row output mismatch");
                            if (errors < 20)
                                $display("  exp row=%0d old=%09x fin=%09x alpha=%04x byp=%0d d=%05x P=%032x",
                                    e_row, e_old, e_fin, e_alpha, e_bypass, e_denom, e_weights);
                            if (errors < 20)
                                $display("  got row=%0d old=%09x fin=%09x alpha=%04x byp=%0d d=%05x P=%032x",
                                    saved_row, saved_old, saved_fin, saved_alpha, saved_bypass, saved_denom, saved_weights);
                        end
                        got = got + 1; exp_valid = exp_valid + 1;
                    end
                end
            end
            if (got != 8) fail("did not drain 8 rows");
            repeat (3) begin
                accept = 1'b1;
                @(negedge clk);
                if (valid === 1'b1) fail("extra valid row after block drained");
            end
            accept = 1'b0;
            if (dbg_go !== exp_go || dbg_exp !== exp_exp || dbg_alpha !== exp_alpha ||
                dbg_p !== exp_p || dbg_valid !== exp_valid) begin
                fail("debug batch counters mismatch");
                if (errors < 20)
                    $display("  dbg got go=%0d exp=%0d alpha=%0d p=%0d valid=%0d ; exp go=%0d exp=%0d alpha=%0d p=%0d valid=%0d",
                             dbg_go, dbg_exp, dbg_alpha, dbg_p, dbg_valid,
                             exp_go, exp_exp, exp_alpha, exp_p, exp_valid);
            end
        end
        if (stall_cycles == 0 || first_stall_cycles == 0 || mid_stall_cycles == 0 ||
            last_stall_cycles == 0)
            fail("backpressure stall coverage incomplete");
        if (errors == 0)
            $display("PASS: tb_p35_opt_sm E=%0d blocks=%0d checks=%0d alpha_batches=%0d stalls=%0d first=%0d mid=%0d last=%0d",
                     E, nb, checks, alpha_batches_run, stall_cycles,
                     first_stall_cycles, mid_stall_cycles, last_stall_cycles);
        else
            $display("FAIL: tb_p35_opt_sm E=%0d blocks=%0d checks=%0d errors=%0d", E, nb, checks, errors);
        $finish;
    end
endmodule
