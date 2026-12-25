`timescale 1ns/1ps
`ifndef DOTMODE
 `define DOTMODE 1
`endif
module tb_dot_ctrl;
  localparam integer MODE = `DOTMODE;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [7:0] a = 0;
  reg [7:0] b = 0;
  wire out_valid;
  wire invalid;
  wire signed [41:0] sum;

  reg [7:0] sa [0:31];
  reg [7:0] sb [0:31];
  integer errors, outputs, checks, j, k, tagid;

  dot8 #(.MODE(MODE)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
    .a(a), .b(b), .out_valid(out_valid), .invalid(invalid), .sum(sum));

  always #5 clk = ~clk;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 25)
        $display("MISMATCH mode=%0d ctrl_step=%0d %0s out_valid=%b invalid=%b sum=%012x",
          MODE, checks, why, out_valid, invalid, sum);
    end
  endtask

  task step(input v, input [7:0] av, input [7:0] bv);
    begin
      @(negedge clk);
      in_valid = v; a = av; b = bv;
      @(posedge clk);
      #1;
      checks = checks + 1;
      if (out_valid !== 1'b0 && out_valid !== 1'b1) bad("out_valid X/Z");
      if (invalid !== 1'b0 && invalid !== 1'b1) bad("invalid X/Z");
      if (out_valid == 1'b0 && invalid !== 1'b0) bad("invalid high without out_valid");
    end
  endtask

  task idle_cycle;
    begin
      step(0, 8'h00, 8'h00);
      if (out_valid !== 1'b0) bad("unexpected out_valid in idle");
    end
  endtask

  task run_seq(input signed [63:0] expv, input expinv, input [1023:0] tag);
    begin
      for (j = 0; j < 32; j = j + 1) begin
        step(1, sa[j], sb[j]);
        if (out_valid !== 1'b0) bad("early out_valid");
      end
      idle_cycle;
      idle_cycle;
      // third edge after the 32nd valid beat: single-cycle output
      step(0, 8'h00, 8'h00);
      if (out_valid !== 1'b1) bad("missing out_valid at t+3");
      else begin
        if (expinv) begin
          if (invalid !== 1'b1) bad("expected invalid=1");
          if (sum !== 42'd0) bad("expected sum=0 for NaN");
        end else begin
          if (invalid !== 1'b0) bad("unexpected invalid");
          if ((^sum) === 1'bx) bad("sum X/Z while valid");
          if (sum !== expv[41:0]) begin
            bad("sum mismatch");
            if (errors <= 25) $display("  tag=%0s exp=%011x act=%011x", tag, expv[41:0], sum);
          end
        end
      end
      outputs = outputs + 1;
      idle_cycle; // drain/no extra output
    end
  endtask

  task reset_check(input [1023:0] tag);
    begin
      @(negedge clk);
      rst_n = 0; in_valid = 0; a = 0; b = 0;
      @(posedge clk); #1;
      if (out_valid !== 1'b0 || invalid !== 1'b0 || sum !== 42'd0) bad("reset did not clear outputs");
      @(negedge clk);
      rst_n = 1;
      @(posedge clk); #1;
      if (out_valid !== 1'b0 || invalid !== 1'b0) bad("output after reset release");
    end
  endtask

  function signed [63:0] mag512(input [7:0] c);
    reg [3:0] e;
    reg [2:0] f;
    reg signed [63:0] m;
    begin
      e = c[6:3]; f = c[2:0];
      if (e == 0) m = f;
      else m = (8 + f) << (e - 1);
      mag512 = c[7] ? -m : m;
    end
  endfunction

  task fill_uniform(input [7:0] ca, input [7:0] cb);
    begin
      for (j = 0; j < 32; j = j + 1) begin sa[j] = ca; sb[j] = cb; end
    end
  endtask

  initial begin
    errors = 0; outputs = 0; checks = 0; tagid = 0;
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;

    // 1) +448 * +448, all 32 same sign, max positive code
    fill_uniform(8'h7E, 8'h7E);
    run_seq(64'sd1683627180032, 0, "max_pos");
    // 2) -448 * -448 -> same positive maximum
    fill_uniform(8'hFE, 8'hFE);
    run_seq(64'sd1683627180032, 0, "max_negneg");
    // 3) +448 * -448 -> negative maximum
    fill_uniform(8'h7E, 8'hFE);
    run_seq(-64'sd1683627180032, 0, "max_neg");
    // 4) +0 * values and -0 equivalence
    fill_uniform(8'h00, 8'h7E); run_seq(64'sd0, 0, "zero_pos");
    fill_uniform(8'h80, 8'h7E); run_seq(64'sd0, 0, "zero_neg");
    fill_uniform(8'h80, 8'h80); run_seq(64'sd0, 0, "negzero_negzero");
    // 5) minimum subnormal products
    fill_uniform(8'h01, 8'h01); run_seq(64'sd32, 0, "minsub_pos");
    fill_uniform(8'h81, 8'h81); run_seq(64'sd32, 0, "minsub_negneg");
    fill_uniform(8'h01, 8'h81); run_seq(-64'sd32, 0, "minsub_neg");
    // 6) positive/negative cancellation (interleaved signs)
    for (j = 0; j < 32; j = j + 1) begin
      if (j < 16) begin sa[j] = 8'h7E; sb[j] = 8'h7E; end
      else begin sa[j] = 8'hFE; sb[j] = 8'h7E; end
    end
    run_seq(-64'sd0, 0, "cancel_zero");
    // 7) mixed-sign cancellation at subnormal scale
    for (j = 0; j < 32; j = j + 1) begin
      if (j < 16) begin sa[j] = 8'h01; sb[j] = 8'h01; end
      else begin sa[j] = 8'h01; sb[j] = 8'h81; end
    end
    run_seq(64'sd0, 0, "cancel_sub");

    // 8) directed NaN first / middle / last (both NaN encodings), with recovery
    fill_uniform(8'h7E, 8'h01);
    sa[0] = 8'h7F;
    run_seq(64'sd0, 1, "nan_first_7f");
    // recovery directly after invalid transaction
    fill_uniform(8'h01, 8'h7E);
    run_seq(64'sd7340032, 0, "recover_after_nan_first");
    fill_uniform(8'h01, 8'h7E);
    sb[15] = 8'hFF;
    run_seq(64'sd0, 1, "nan_mid_ff");
    fill_uniform(8'h01, 8'h7E);
    run_seq(64'sd7340032, 0, "recover_after_nan_mid");
    fill_uniform(8'h01, 8'h7E);
    sa[31] = 8'hFF; sb[31] = 8'h7F;
    run_seq(64'sd0, 1, "nan_last_both");
    fill_uniform(8'h01, 8'h7E);
    run_seq(64'sd7340032, 0, "recover_after_nan_last");

    // 9) 31 bubbles between accepted beats, then t+3 output from 32nd accepted beat
    fill_uniform(8'h10, 8'h08); // code 0x10=0.03125, 0x08=0.015625 -> scaled 16*4=64/pair*32=2048
    for (j = 0; j < 32; j = j + 1) begin
      step(1, sa[j], sb[j]);
      if (out_valid !== 1'b0) bad("bubble: early out_valid");
      if (j < 31) begin
        idle_cycle;
      end
    end
    idle_cycle; // t+1 bubble
    idle_cycle; // t+2 bubble
    step(0, 8'h00, 8'h00); // t+3 must output despite bubbles
    if (out_valid !== 1'b1 || invalid !== 1'b0 || sum !== 42'sd4096)
      bad("bubble transaction output mismatch");
    outputs = outputs + 1;
    idle_cycle;

    // 10) back-to-back transactions, no gap, outputs spaced 32 cycles
    // A: all 0x08*0x08 => 4*4=16/pair*32=512 ; B: all 0x10*0x10 => 16*16=256/pair*32=8192
    for (j = 0; j < 32; j = j + 1) begin
      step(1, 8'h08, 8'h08);
      if (out_valid !== 1'b0) bad("b2b A early output");
    end
    for (k = 0; k < 32; k = k + 1) begin
      step(1, 8'h10, 8'h10);
      if (k == 2) begin
        if (out_valid !== 1'b1 || invalid !== 1'b0 || sum !== 42'sd2048) bad("b2b output A mismatch");
        outputs = outputs + 1;
      end else if (out_valid !== 1'b0) bad("b2b unexpected output during B");
    end
    idle_cycle;
    idle_cycle;
    step(0, 8'h00, 8'h00);
    if (out_valid !== 1'b1 || invalid !== 1'b0 || sum !== 42'sd8192) bad("b2b output B mismatch");
    outputs = outputs + 1;
    idle_cycle;
    idle_cycle;

    // 11) reset before the 32nd beat: 31 beats then reset; partial must never output
    for (j = 0; j < 31; j = j + 1) begin
      step(1, 8'h7E, 8'h7E);
      if (out_valid !== 1'b0) bad("pre-last early output");
    end
    reset_check("reset_before_last");
    fill_uniform(8'h08, 8'h08); // 2048
    run_seq(64'sd2048, 0, "after_reset_before_last");
    idle_cycle; idle_cycle;

    // 12) reset after the 32nd beat but before output
    for (j = 0; j < 32; j = j + 1) begin
      step(1, 8'h7E, 8'h7E);
      if (out_valid !== 1'b0) bad("post-last early output");
    end
    reset_check("reset_after_last");
    idle_cycle; idle_cycle; // would have been output window, must stay idle
    fill_uniform(8'h10, 8'h10); // 8192
    run_seq(64'sd8192, 0, "after_reset_after_last");
    idle_cycle; idle_cycle; idle_cycle;

    if (errors == 0)
      $display("PASS dot_ctrl mode=%0d directed_outputs=22 checks=%0d outputs=%0d errors=0", MODE, checks, outputs);
    else
      $display("FAIL dot_ctrl mode=%0d checks=%0d outputs=%0d errors=%0d", MODE, checks, outputs, errors);
    $finish;
  end
endmodule
