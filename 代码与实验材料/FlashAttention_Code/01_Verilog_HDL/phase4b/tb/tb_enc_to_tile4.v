`timescale 1ns/1ps
// Full XSim flow sample: actual enc8 encodes all 512 Q + 512 K raw UQ8.8
// values for sample 0, stores its own output bytes, then streams those stored
// codes through tile4 for the complete 16x16 direct-mode score matrix.
module tb_enc_to_tile4;
  reg clk = 0;
  reg rst_n = 0;
  // encoder
  reg enc_valid = 0;
  reg [15:0] enc_x = 0;
  wire enc_ov;
  wire [7:0] enc_code;
  reg [15:0] rawmem [0:1023];
  reg [7:0] expcodes [0:1023];
  reg [7:0] qmem [0:511];
  reg [7:0] kmem [0:511];
  reg [1023:0] rawfile, codefile, expfile, outfile;
  integer fdout;
  integer e, i, enc_count, enc_errors, row, col, b, c, r, ch, f;
  integer cyc, beat, errors, checks, rowcount, first_row, last_row, last_row_cycle;
  integer qb, kb, sched_block, sched_start, row_r, expidx, done;
  reg [7:0] first_code, last_code;
  reg [31:0] qw, kw;
  reg [41:0] expsum;
  wire [7:0] b0, b1, b2, b3;

  enc8 u_enc(.clk(clk), .rst_n(rst_n), .in_valid(enc_valid), .x(enc_x),
             .out_valid(enc_ov), .code(enc_code));

  // tile4 phase signals
  reg tile_valid = 0;
  reg [31:0] tile_q = 0, tile_k = 0;
  wire row_valid;
  wire [2:0] row_id;
  wire [167:0] row_sum;
  wire [3:0] row_err;
  reg [41:0] expmem [0:255];

  tile #(.N(4)) u_tile(.clk(clk), .rst_n(rst_n), .in_valid(tile_valid),
    .q(tile_q), .k(tile_k), .row_valid(row_valid), .row_id(row_id),
    .row_sum(row_sum), .row_err(row_err));

  always #5 clk = ~clk;

  initial begin
    errors = 0; checks = 0; rowcount = 0; first_row = -1; last_row = -1;
    last_row_cycle = -1; sched_block = -1; sched_start = -1; done = 0;
    enc_count = 0; enc_errors = 0; first_code = 0; last_code = 0;
    if (!$value$plusargs("RAW=%s", rawfile)) rawfile = "";
    if (!$value$plusargs("CODES=%s", codefile)) codefile = "";
    if (!$value$plusargs("EXP=%s", expfile)) expfile = "";
    if (!$value$plusargs("OUT=%s", outfile)) outfile = "";
    #1;
    $readmemh(rawfile, rawmem);
    $readmemh(codefile, expcodes);
    $readmemh(expfile, expmem);
    fdout = $fopen(outfile, "w");
    if (fdout == 0) begin
      $display("FAIL enc_to_tile4 cannot open trace");
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    // ---- phase 1: 1024 consecutive encoder samples, sample 0 accepted on edge 0
    enc_valid = 1; enc_x = rawmem[0];
    for (e = 0; e <= 1024; e = e + 1) begin
      @(posedge clk);
      #1;
      if (enc_ov !== 1'b0 && enc_ov !== 1'b1) begin
        enc_errors = enc_errors + 1;
        $display("ENC_MISMATCH edge=%0d out_valid unknown", e);
      end
      if (e >= 1) begin
        i = e - 1;
        if (enc_ov !== 1'b1) begin
          enc_errors = enc_errors + 1;
          if (enc_errors <= 10) $display("ENC_MISMATCH edge=%0d missing out_valid idx=%0d", e, i);
        end else begin
          if ((^enc_code) === 1'bx) begin
            enc_errors = enc_errors + 1;
            if (enc_errors <= 10) $display("ENC_MISMATCH edge=%0d code X idx=%0d", e, i);
          end
          if (enc_code !== expcodes[i]) begin
            enc_errors = enc_errors + 1;
            if (enc_errors <= 10) $display("ENC_MISMATCH edge=%0d idx=%0d exp=%02x act=%02x", e, i, expcodes[i], enc_code);
          end
          if (i < 512) qmem[i] = enc_code;
          else kmem[i-512] = enc_code;
          if (enc_count == 0) first_code = enc_code;
          last_code = enc_code;
          enc_count = enc_count + 1;
        end
      end else if (enc_ov !== 1'b0) begin
        enc_errors = enc_errors + 1;
        $display("ENC_MISMATCH edge=%0d unexpected out_valid", e);
      end
      @(negedge clk);
      if (e + 1 < 1024) begin
        enc_valid = 1; enc_x = rawmem[e+1];
      end else begin
        enc_valid = 0; enc_x = 0;
      end
    end
    $fdisplay(fdout, "ENC_PHASE count=%0d errors=%0d first_code=%02x last_code=%02x", enc_count, enc_errors, first_code, last_code);
    if (enc_count == 1024 && enc_errors == 0)
      $display("ENC_PHASE PASS count=1024 first_code=%02x last_code=%02x errors=0", first_code, last_code);

    // ---- phase 2: stream stored Q/K codes through tile4, 16 blocks x 32 beats
    repeat (2) @(posedge clk);
    @(negedge clk);
    cyc = 0; beat = 0;
    tile_valid = 1;
    tile_q = {qmem[3*32+0], qmem[2*32+0], qmem[1*32+0], qmem[0*32+0]};
    tile_k = {kmem[3*32+0], kmem[2*32+0], kmem[1*32+0], kmem[0*32+0]};
    while (!done) begin
      @(posedge clk);
      if (tile_valid) begin
        if ((beat % 32) == 31) begin
          sched_block = beat / 32;
          sched_start = cyc + 4;
        end
        beat = beat + 1;
      end
      #1;
      if (row_valid !== 1'b0 && row_valid !== 1'b1) begin
        errors = errors + 1;
        $display("MISMATCH cyc=%0d row_valid unknown", cyc);
      end
      $fwrite(fdout, "%0d %0d %0d %0x", cyc, row_valid, row_id, row_err);
      for (c = 0; c < 4; c = c + 1)
        $fwrite(fdout, " %011x", row_sum[42*c +: 42]);
      $fwrite(fdout, "\n");
      if (sched_block >= 0 && cyc >= sched_start && cyc < sched_start + 4) begin
        row_r = cyc - sched_start;
        if (row_valid !== 1'b1) begin
          errors = errors + 1;
          $display("MISMATCH cyc=%0d missing row_valid block=%0d row=%0d", cyc, sched_block, row_r);
        end else begin
          if (first_row < 0) first_row = cyc;
          last_row = cyc; last_row_cycle = cyc;
          rowcount = rowcount + 1;
          if (row_id !== row_r[2:0]) begin
            errors = errors + 1;
            $display("MISMATCH cyc=%0d row_id exp=%0d act=%0d", cyc, row_r, row_id);
          end
          if (row_err !== 4'b0) begin
            errors = errors + 1;
            $display("MISMATCH cyc=%0d row_err exp=0 act=%x", cyc, row_err);
          end
          if ((^row_sum) === 1'bx) begin
            errors = errors + 1;
            $display("MISMATCH cyc=%0d row_sum X", cyc);
          end
          for (c = 0; c < 4; c = c + 1) begin
            expidx = (sched_block*4 + row_r)*4 + c;
            expsum = expmem[expidx];
            if (row_sum[42*c +: 42] !== expsum) begin
              errors = errors + 1;
              if (errors <= 10)
                $display("MISMATCH block=%0d row=%0d col=%0d exp=%011x act=%011x", sched_block, row_r, c, expsum, row_sum[42*c +: 42]);
            end
            checks = checks + 1;
          end
        end
        if (row_r == 3) sched_block = -1;
      end else if (row_valid !== 1'b0) begin
        errors = errors + 1;
        if (errors <= 10) $display("MISMATCH cyc=%0d unexpected row_valid row_id=%0d", cyc, row_id);
      end
      if (beat >= 512 && sched_block < 0 && last_row_cycle >= 0 && cyc >= last_row_cycle + 3) begin
        done = 1;
      end else begin
        @(negedge clk);
        cyc = cyc + 1;
        if (beat < 512) begin
          tile_valid = 1;
          b = beat / 32;
          f = beat % 32;
          qb = b / 4;
          kb = b % 4;
          tile_q = {qmem[(qb*4+3)*32+f], qmem[(qb*4+2)*32+f], qmem[(qb*4+1)*32+f], qmem[(qb*4+0)*32+f]};
          tile_k = {kmem[(kb*4+3)*32+f], kmem[(kb*4+2)*32+f], kmem[(kb*4+1)*32+f], kmem[(kb*4+0)*32+f]};
        end else begin
          tile_valid = 0; tile_q = 0; tile_k = 0;
        end
      end
    end
    $fclose(fdout);
    if (rowcount != 64) errors = errors + 1;
    if (checks != 256) errors = errors + 1;
    if (errors == 0 && enc_count == 1024 && enc_errors == 0 && rowcount == 64 && checks == 256)
      $display("PASS enc_to_tile4 enc_count=%0d total_rows=%0d scores=%0d first_row_edge=%0d last_row_edge=%0d errors=0", enc_count, rowcount, checks, first_row, last_row);
    else
      $display("FAIL enc_to_tile4 enc_count=%0d enc_errors=%0d rows=%0d checks=%0d first_row=%0d last_row=%0d errors=%0d", enc_count, enc_errors, rowcount, checks, first_row, last_row, errors);
    $finish;
  end
endmodule
