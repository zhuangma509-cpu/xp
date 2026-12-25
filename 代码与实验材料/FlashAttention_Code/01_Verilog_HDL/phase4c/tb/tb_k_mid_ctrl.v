`timescale 1ns/1ps
module tb_k_mid_ctrl;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [63:0] in_word = 0;
  wire in_ready;
  wire out_valid;
  wire [31:0] out_word;

  k_mid_pre dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                .in_ready(in_ready), .in_word(in_word),
                .out_valid(out_valid), .out_word(out_word));

  always #5 clk = ~clk;

  reg [63:0] imem [0:1023];   // 8 directed frames x 128 beats
  reg [31:0] emem [0:1023];
  reg [1023:0] ifile, efile;
  integer errors, edges, frames_checked, words_checked, b, j;
  integer first_out_e, last_out_e, waited, got, started, fi;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 25)
        $display("MISMATCH k_mid_ctrl edge=%0d %0s in_ready=%b out_valid=%b out_word=%08x",
          edges, why, in_ready, out_valid, out_word);
    end
  endtask

  task step_edge;
    begin
      @(posedge clk);
      #1;
      edges = edges + 1;
    end
  endtask

  task send_beat(input [63:0] w);
    begin
      @(negedge clk);
      in_valid = 1;
      in_word = w;
      #1;
      while (in_ready !== 1'b1) begin
        if (out_valid !== 1'b0) bad("unexpected output while stalled send");
        step_edge;
        @(negedge clk);
        #1;
      end
      step_edge;
    end
  endtask

  task idle_cycle;
    begin
      @(negedge clk);
      in_valid = 0;
      in_word = 64'd0;
      #1;
      if (out_valid !== 1'b0) bad("unexpected output during idle");
      step_edge;
    end
  endtask

  task send_frame_clean(input integer frame);
    begin
      for (b = 0; b < 128; b = b + 1)
        send_beat(imem[frame * 128 + b]);
      @(negedge clk);
      in_valid = 0;
      in_word = 64'd0;
    end
  endtask

  task receive_frame_clean(input integer frame);
    begin
      got = 0;
      started = 0;
      waited = 0;
      first_out_e = -1;
      last_out_e = -1;
      while ((got < 128) && (waited < 600)) begin
        step_edge;
        if (out_valid === 1'b1) begin
          if ((^out_word) === 1'bx) bad("out_word X/Z while valid");
          if (!started) begin
            started = 1;
            first_out_e = edges;
          end
          if (out_word !== emem[frame * 128 + got]) begin
            bad("out word mismatch");
            if (errors <= 25)
              $display("  frame=%0d beat=%0d expect=%08x actual=%08x",
                       frame, got, emem[frame * 128 + got], out_word);
          end
          last_out_e = edges;
          got = got + 1;
          words_checked = words_checked + 1;
        end else if (out_valid === 1'b0) begin
          if (started) bad("gap in 128-beat output");
        end else begin
          bad("out_valid X/Z");
        end
        waited = waited + 1;
      end
      if (got != 128) bad("missing output beats");
      step_edge;
      if (out_valid !== 1'b0) bad("out_valid did not drop after last beat");
      frames_checked = frames_checked + 1;
    end
  endtask

  task send_frame_with_bubbles(input integer frame);
    begin
      // idle before first beat, then periodic bubbles; last input has idle after it
      idle_cycle;
      for (b = 0; b < 128; b = b + 1) begin
        if ((b == 1) || (b == 17) || (b == 64) || (b == 100)) idle_cycle;
        if (b == 64) idle_cycle;
        send_beat(imem[frame * 128 + b]);
      end
      @(negedge clk);
      in_valid = 0;
      in_word = 64'd0;
    end
  endtask

  task assert_reset_checked(input hold_valid);
    begin
      @(negedge clk);
      rst_n = 0;
      in_valid = hold_valid;
      in_word = 64'h0123_4567_89ab_cdef;
      step_edge;
      if (in_ready !== 1'b0) bad("in_ready high in reset");
      if (out_valid !== 1'b0) bad("out_valid high in reset");
      if (out_word !== 32'd0) bad("out_word not cleared by reset");
      step_edge;
      if (in_ready !== 1'b0 || out_valid !== 1'b0) bad("reset hold not clear");
      @(negedge clk);
      rst_n = 1;
      in_valid = 0;
      in_word = 64'd0;
      // three idle guarded edges: no stale output, ready becomes high
      for (j = 0; j < 3; j = j + 1) begin
        step_edge;
        if (out_valid !== 1'b0) bad("stale output after reset release");
        if (in_ready !== 1'b1) bad("in_ready not high after reset release");
      end
    end
  endtask

  initial begin
    errors = 0; edges = 0; frames_checked = 0; words_checked = 0;
    if (!$value$plusargs("IN=%s", ifile)) ifile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    #1;
    $readmemh(ifile, imem);
    $readmemh(efile, emem);
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    for (j = 0; j < 2; j = j + 1) begin
      step_edge;
      if (in_ready !== 1'b1 || out_valid !== 1'b0) bad("idle after reset");
    end

    // Frames 0..4: direct normal/edge data (constant, odd sum, last-row refresh,
    // cross-block extremes, positive/negative residuals).
    for (fi = 0; fi < 5; fi = fi + 1) begin
      send_frame_clean(fi);
      receive_frame_clean(fi);
    end

    // Frame 5: input bubbles before/inside/after frame; output must still be 128 consecutive.
    send_frame_with_bubbles(5);
    receive_frame_clean(5);

    // Reset during input: 37 beats of frame 6 accepted, then synchronous reset.
    for (b = 0; b < 37; b = b + 1)
      send_beat(imem[6 * 128 + b]);
    assert_reset_checked(1'b1);
    // Fresh frame 7 after reset must be exact.
    send_frame_clean(7);
    receive_frame_clean(7);

    // Reset during readback: frame 6 starts, capture 20 valid beats, then reset.
    send_frame_clean(6);
    got = 0; started = 0; waited = 0;
    while ((got < 20) && (waited < 600)) begin
      step_edge;
      if (out_valid === 1'b1) begin
        started = 1;
        if ((^out_word) === 1'bx) bad("out_word X/Z before reset");
        if (out_word !== emem[6 * 128 + got]) bad("pre-reset readback mismatch");
        got = got + 1;
      end else if (out_valid !== 1'b0) begin
        bad("out_valid X/Z before reset");
      end else if (started) begin
        bad("gap before reset");
      end
      waited = waited + 1;
    end
    if (got != 20) bad("failed to capture 20 beats before reset");
    assert_reset_checked(1'b0);
    // Clean frame after mid-readback reset.
    send_frame_clean(0);
    receive_frame_clean(0);

    // Reset during idle/after last output to confirm clean clear.
    send_frame_clean(1);
    receive_frame_clean(1);
    assert_reset_checked(1'b0);
    send_frame_clean(2);
    receive_frame_clean(2);

    if (errors == 0 && words_checked == 10 * 128)
      $display("PASS k_mid_ctrl frames_checked=%0d words_checked=%0d edges=%0d errors=0 tests=constant_col,odd_extreme_sum,last_row_refresh,cross_block_extreme,pos_neg_residual,bubbles,reset_mid_input,reset_mid_readback,consecutive_restart",
        frames_checked, words_checked, edges);
    else
      $display("FAIL k_mid_ctrl frames_checked=%0d words_checked=%0d errors=%0d",
        frames_checked, words_checked, errors);
    $finish;
  end
endmodule
