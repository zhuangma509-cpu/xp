`timescale 1ns/1ps
`ifndef TILEN
 `define TILEN 4
`endif
// Per-sample tile combo test: full 16x16 block grid (16 blocks N=4, 4 blocks N=8).
// PACE=0 continuous, PACE=1 shared fixed bubble trace (cycle-indexed).
module tb_tile_combo;
  localparam integer N = `TILEN;
  localparam integer NB4 = (16 / N) * (16 / N);
  localparam integer NB = NB4 * 32;
  localparam integer NROWS = NB4 * N;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [8*N-1:0] q = 0;
  reg [8*N-1:0] k = 0;
  wire row_valid;
  wire [2:0] row_id;
  wire [42*N-1:0] row_sum;
  wire [N-1:0] row_err;

  reg [16*N-1:0] imem [0:NB-1];
  reg [41:0] expmem [0:NROWS*N-1];
  reg [N-1:0] errmem [0:NROWS-1];
  reg [1023:0] ifile, efile, rfile, tfile;
  integer fdo, cyc, beat, errors, checks, rowcount, first_row, last_row;
  integer pace, sched_block, sched_start, row_r, c, expidx, last_row_cycle, done;
  reg expvalid;
  reg [41:0] expsum;

  tile #(.N(N)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .q(q), .k(k),
    .row_valid(row_valid), .row_id(row_id), .row_sum(row_sum), .row_err(row_err));

  always #5 clk = ~clk;

  function automatic integer pace_ok(input integer cy);
    begin
      if (pace == 0) pace_ok = 1;
      else pace_ok = (((cy % 11) != 3) && ((cy % 11) != 4) && ((cy % 11) != 9) &&
                      ((cy % 7) != 2)) ? 1 : 0;
    end
  endfunction

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 10)
        $display("MISMATCH N=%0d pace=%0d cyc=%0d beat=%0d %0s row_valid=%b row_id=%0d row_err=%0x",
          N, pace, cyc, beat, why, row_valid, row_id, row_err);
    end
  endtask

  initial begin
    errors = 0; checks = 0; rowcount = 0; first_row = -1; last_row = -1;
    sched_block = -1; sched_start = -1; last_row_cycle = -1; done = 0;
    if (!$value$plusargs("IN=%s", ifile)) ifile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    if (!$value$plusargs("ERR=%s", rfile)) rfile = "";
    if (!$value$plusargs("TRACE=%s", tfile)) tfile = "";
    if (!$value$plusargs("PACE=%d", pace)) pace = 0;
    #1;
    $readmemh(ifile, imem);
    $readmemh(efile, expmem);
    $readmemh(rfile, errmem);
    fdo = $fopen(tfile, "w");
    if (fdo == 0) begin
      $display("FAIL tile_combo N=%0d cannot open trace", N);
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    cyc = 0; beat = 0;
    if (pace_ok(0)) begin
      in_valid = 1; q = imem[0][8*N-1:0]; k = imem[0][16*N-1:8*N];
    end else begin
      in_valid = 0; q = 0; k = 0;
    end
    while (!done) begin
      @(posedge clk);
      if (in_valid) begin
        if ((beat % 32) == 31) begin
          sched_block = beat / 32;
          sched_start = cyc + 4;
        end
        beat = beat + 1;
      end
      #1;
      if (row_valid !== 1'b0 && row_valid !== 1'b1) bad("row_valid unknown");
      $fwrite(fdo, "%0d %0d %0d %0x", cyc, row_valid, row_id, row_err);
      for (c = 0; c < N; c = c + 1)
        $fwrite(fdo, " %011x", row_sum[42*c +: 42]);
      $fwrite(fdo, "\n");
      expvalid = 0;
      if (sched_block >= 0 && cyc >= sched_start && cyc < sched_start + N)
        expvalid = 1;
      if (expvalid) begin
        row_r = cyc - sched_start;
        if (row_valid !== 1'b1) bad("missing row_valid");
        else begin
          if (first_row < 0) first_row = cyc;
          last_row = cyc; last_row_cycle = cyc;
          rowcount = rowcount + 1;
          if (row_id !== row_r[2:0]) bad("row_id mismatch");
          if ((^row_sum) === 1'bx) bad("row_sum has X/Z while valid");
          if ((^row_err) === 1'bx) bad("row_err has X/Z while valid");
          if (row_err !== errmem[sched_block*N + row_r]) bad("row_err mismatch");
          for (c = 0; c < N; c = c + 1) begin
            expidx = (sched_block*N + row_r)*N + c;
            expsum = expmem[expidx];
            if (row_sum[42*c +: 42] !== expsum) begin
              bad("row_sum mismatch");
              if (errors <= 10)
                $display("  block=%0d row=%0d col=%0d exp=%011x act=%011x", sched_block, row_r, c, expsum, row_sum[42*c +: 42]);
            end
            checks = checks + 1;
          end
        end
        if (row_r == N - 1) sched_block = -1;
      end else begin
        if (row_valid !== 1'b0) bad("unexpected row_valid");
      end
      if (beat >= NB && sched_block < 0 && last_row_cycle >= 0 &&
          cyc >= last_row_cycle + 3) done = 1;
      if (!done) begin
        @(negedge clk);
        cyc = cyc + 1;
        if (beat < NB && pace_ok(cyc)) begin
          in_valid = 1;
          q = imem[beat][8*N-1:0];
          k = imem[beat][16*N-1:8*N];
        end else begin
          in_valid = 0; q = 0; k = 0;
        end
      end
    end
    $fclose(fdo);
    if (checks != NROWS * N) bad("check count");
    if (rowcount != NROWS) bad("row count");
    if (errors == 0 && checks == NROWS * N && rowcount == NROWS)
      $display("PASS tile_combo N=%0d pace=%0d blocks=%0d rows=%0d checks=%0d first_row_edge=%0d last_row_edge=%0d errors=0 total_cycles=%0d",
        N, pace, NB4, rowcount, checks, first_row, last_row, cyc + 1);
    else
      $display("FAIL tile_combo N=%0d pace=%0d blocks=%0d rows=%0d checks=%0d first_row_edge=%0d last_row_edge=%0d errors=%0d total_cycles=%0d",
        N, pace, NB4, rowcount, checks, first_row, last_row, errors, cyc + 1);
    $finish;
  end
endmodule
