`timescale 1ns/1ps
`ifndef MAXF
 `define MAXF 200
`endif
module tb_k_mid_to_tile4;
  localparam integer NF = `MAXF;
  localparam integer NBW = NF * 128;
  localparam integer NQ = NF * 16 * 32;
  localparam integer NROWS = NF * 16 * 4;
  localparam integer NSUM = NROWS * 4;

  reg clk = 0;
  always #5 clk = ~clk;

  reg rst_n = 0;

  // Preprocessor DUT interface.
  reg pre_in_valid = 0;
  wire pre_in_ready;
  reg [63:0] pre_in_word = 0;
  wire pre_out_valid;
  wire [31:0] pre_out_word;

  k_mid_pre pre_dut(.clk(clk), .rst_n(rst_n),
    .in_valid(pre_in_valid), .in_ready(pre_in_ready), .in_word(pre_in_word),
    .out_valid(pre_out_valid), .out_word(pre_out_word));

  // Formal tile4 DUT interface.
  reg tile_in_valid = 0;
  reg [31:0] tile_q = 0;
  reg [31:0] tile_k = 0;
  wire tile_row_valid;
  wire [2:0] tile_row_id;
  wire [167:0] tile_row_sum;
  wire [3:0] tile_row_err;

  tile #(.N(4)) tile_dut(.clk(clk), .rst_n(rst_n), .in_valid(tile_in_valid),
    .q(tile_q), .k(tile_k),
    .row_valid(tile_row_valid), .row_id(tile_row_id),
    .row_sum(tile_row_sum), .row_err(tile_row_err));

  reg [63:0] in_mem [0:NBW-1];
  reg [31:0] mid_exp [0:NBW-1];
  reg [31:0] q_mem [0:NQ-1];
  reg [41:0] sum_exp [0:NSUM-1];
  reg [1023:0] in_file, mid_file, q_file, sum_file, omid_file, orow_file;

  reg [7:0] kbuf [0:511];

  integer errors, edges, frames_done, mid_words, mid_bytes, first_mismatch_beat;
  integer tile_rows, tile_scores, tile_row_valid_edges, wait_cycles;
  integer f, b, beat, blk, qb, kb, fidx, ch, col, c, got, started;
  integer mid_fdo, row_fdo;
  reg first_mismatch_seen;
  reg [31:0] exp_mid_word;
  reg [31:0] kword;
  reg [41:0] exp_sum;
  reg [41:0] act_sum;
  reg signed [41:0] act_signed;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 30)
        $display("MISMATCH k_mid_to_tile4 edge=%0d frame=%0d tile_row=%0d %0s",
          edges, frames_done, tile_rows, why);
    end
  endtask

  task step_edge;
    begin
      @(posedge clk);
      #1;
      edges = edges + 1;
    end
  endtask

  task handle_tile_row;
    begin
      if ((tile_row_valid !== 1'b0) && (tile_row_valid !== 1'b1))
        bad("tile row_valid X/Z");
      if (tile_row_valid === 1'b1) begin
        if (tile_rows >= NROWS) begin
          bad("extra tile row_valid beyond expected rows");
        end else begin
          if ((^tile_row_sum) === 1'bx) bad("tile row_sum has X/Z");
          if ((^tile_row_err) === 1'bx) bad("tile row_err has X/Z");
          if (tile_row_id !== (tile_rows % 4)) begin
            bad("tile row_id mismatch");
          end
          if (tile_row_err !== 4'b0000) bad("tile row_err nonzero");
          $fwrite(row_fdo, "%04d %0d %0x", tile_rows / 4, tile_row_id, tile_row_err);
          for (c = 0; c < 4; c = c + 1) begin
            act_sum = tile_row_sum[42*c +: 42];
            exp_sum = sum_exp[tile_rows * 4 + c];
            if (act_sum !== exp_sum) begin
              bad("tile row_sum mismatch");
              if (errors <= 30)
                $display("  tile_row=%0d col=%0d exp=%011x act=%011x",
                  tile_rows, c, exp_sum, act_sum);
            end
            $fwrite(row_fdo, " %011x", act_sum);
            tile_scores = tile_scores + 1;
          end
          $fwrite(row_fdo, "\n");
          tile_rows = tile_rows + 1;
        end
      end
    end
  endtask

  task send_pre_beat(input [63:0] w);
    begin
      @(negedge clk);
      pre_in_valid = 1;
      pre_in_word = w;
      #1;
      while (pre_in_ready !== 1'b1) begin
        step_edge;
        @(negedge clk);
        #1;
      end
      step_edge;
    end
  endtask

  initial begin
    errors = 0; edges = 0; frames_done = 0; mid_words = 0; mid_bytes = 0;
    first_mismatch_beat = -1; first_mismatch_seen = 0;
    tile_rows = 0; tile_scores = 0; tile_row_valid_edges = 0;
    if (!$value$plusargs("IN=%s", in_file)) in_file = "";
    if (!$value$plusargs("MIDEXP=%s", mid_file)) mid_file = "";
    if (!$value$plusargs("Q=%s", q_file)) q_file = "";
    if (!$value$plusargs("SUME=%s", sum_file)) sum_file = "";
    if (!$value$plusargs("OUTMID=%s", omid_file)) omid_file = "";
    if (!$value$plusargs("OUTROWS=%s", orow_file)) orow_file = "";
    #1;
    $readmemh(in_file, in_mem);
    $readmemh(mid_file, mid_exp);
    $readmemh(q_file, q_mem);
    $readmemh(sum_file, sum_exp);
    mid_fdo = $fopen(omid_file, "w");
    row_fdo = $fopen(orow_file, "w");
    if (mid_fdo == 0 || row_fdo == 0) begin
      $display("FAIL k_mid_to_tile4 cannot open output files");
      $finish;
    end

    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    step_edge;
    if (pre_in_ready !== 1'b1 || pre_out_valid !== 1'b0) bad("pre idle after reset");
    handle_tile_row;

    for (f = 0; f < NF; f = f + 1) begin
      // ---- K frame through the new midpoint preprocessor ----
      for (b = 0; b < 128; b = b + 1)
        send_pre_beat(in_mem[f * 128 + b]);
      @(negedge clk);
      pre_in_valid = 0;
      pre_in_word = 64'd0;

      got = 0;
      started = 0;
      wait_cycles = 0;
      while ((got < 128) && (wait_cycles < 600)) begin
        step_edge;
        handle_tile_row;
        if (pre_out_valid === 1'b1) begin
          if (!started) started = 1;
          if ((^pre_out_word) === 1'bx) bad("pre out_word X/Z");
          exp_mid_word = mid_exp[f * 128 + got];
          if (pre_out_word !== exp_mid_word) begin
            bad("pre out_word mismatch vs expected mid");
            if (!first_mismatch_seen) begin
              first_mismatch_seen = 1;
              first_mismatch_beat = f * 128 + got;
              $display("FIRST_MISMATCH frame=%0d beat=%0d word_index=%0d exp=%08x actual=%08x",
                f, got, first_mismatch_beat, exp_mid_word, pre_out_word);
            end
          end
          // Capture actual output bytes into row-major K buffer [row*32+col].
          // beat b = row*8 + group, lane l = column 4*group+l.
          kbuf[(got / 8) * 32 + (got % 8) * 4 + 0] = pre_out_word[7:0];
          kbuf[(got / 8) * 32 + (got % 8) * 4 + 1] = pre_out_word[15:8];
          kbuf[(got / 8) * 32 + (got % 8) * 4 + 2] = pre_out_word[23:16];
          kbuf[(got / 8) * 32 + (got % 8) * 4 + 3] = pre_out_word[31:24];
          $fwrite(mid_fdo, "%0d %0d %08x\n", f, got, pre_out_word);
          mid_words = mid_words + 1;
          mid_bytes = mid_bytes + 4;
          got = got + 1;
        end else if (pre_out_valid === 1'b0) begin
          if (started) bad("gap in pre 128-beat output");
        end else begin
          bad("pre out_valid X/Z");
        end
        wait_cycles = wait_cycles + 1;
      end
      if (got != 128) bad("missing pre output beats");
      step_edge;
      handle_tile_row;
      if (pre_out_valid !== 1'b0) bad("pre out_valid did not drop after 128 beats");
      if (pre_in_ready !== 1'b1) bad("pre in_ready not high for next frame");

      // ---- Reordered TB buffer feeds formal tile4: 16 blocks x 32 features ----
      for (blk = 0; blk < 16; blk = blk + 1) begin
        qb = blk / 4;
        kb = blk % 4;
        for (beat = 0; beat < 32; beat = beat + 1) begin
          kword = 32'd0;
          for (ch = 0; ch < 4; ch = ch + 1)
            kword = kword | (kbuf[(kb * 4 + ch) * 32 + beat] << (8 * ch));
          @(negedge clk);
          tile_in_valid = 1;
          tile_q = q_mem[(f * 16 + blk) * 32 + beat];
          tile_k = kword;
          step_edge;
          handle_tile_row;
        end
      end
      @(negedge clk);
      tile_in_valid = 0;
      tile_q = 0;
      tile_k = 0;

      wait_cycles = 0;
      while ((tile_rows < (f + 1) * 64) && (wait_cycles < 80)) begin
        step_edge;
        handle_tile_row;
        wait_cycles = wait_cycles + 1;
      end
      if (tile_rows != (f + 1) * 64) bad("tile rows not drained after frame");
      // A couple of guard cycles: no extra rows before the next frame.
      step_edge;
      handle_tile_row;
      if (tile_row_valid !== 1'b0) bad("tile row_valid high after frame drain");
      step_edge;
      handle_tile_row;
      if (tile_row_valid !== 1'b0) bad("tile row_valid high in guard cycle");

      frames_done = frames_done + 1;
    end

    $fclose(mid_fdo);
    $fclose(row_fdo);
    if (errors == 0 && frames_done == NF && mid_words == NBW && mid_bytes == NBW * 4 &&
        tile_rows == NROWS && tile_scores == NSUM)
      $display("PASS k_mid_to_tile4 frames=%0d mid_words=%0d mid_bytes=%0d tile_rows=%0d scores=%0d edges=%0d errors=0",
        frames_done, mid_words, mid_bytes, tile_rows, tile_scores, edges);
    else
      $display("FAIL k_mid_to_tile4 frames=%0d mid_words=%0d mid_bytes=%0d tile_rows=%0d scores=%0d edges=%0d errors=%0d first_mismatch_beat=%0d",
        frames_done, mid_words, mid_bytes, tile_rows, tile_scores, edges, errors, first_mismatch_beat);
    $finish;
  end
endmodule
