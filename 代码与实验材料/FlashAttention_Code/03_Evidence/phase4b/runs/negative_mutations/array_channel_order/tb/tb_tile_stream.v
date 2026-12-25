`timescale 1ns/1ps
`ifndef TILEN
 `define TILEN 4
`endif
`ifndef NBEATS
 `define NBEATS 32
`endif
module tb_tile_stream;
  localparam integer N = `TILEN;
  localparam integer NB = `NBEATS;
  localparam integer NB4 = NB / 32;       // blocks
  localparam integer NROWS = NB4 * N;     // expected emitted rows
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
  reg [1023:0] ifile, efile, rfile, ofile;
  integer e, errors, checks, rowcount, first_row, last_row;
  integer b, r, c, expidx;
  reg expvalid;
  reg [41:0] expsum;
  integer fdo;

  tile #(.N(N)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .q(q), .k(k),
    .row_valid(row_valid), .row_id(row_id), .row_sum(row_sum), .row_err(row_err));

  always #5 clk = ~clk;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 10)
        $display("MISMATCH N=%0d edge=%0d block=%0d row=%0d %0s row_valid=%b row_id=%0d row_err=%b",
          N, e, b, r, why, row_valid, row_id, row_err);
    end
  endtask

  initial begin
    errors = 0; checks = 0; rowcount = 0; first_row = -1; last_row = -1;
    if (!$value$plusargs("IN=%s", ifile)) ifile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    if (!$value$plusargs("ERR=%s", rfile)) rfile = "";
    if (!$value$plusargs("OUT=%s", ofile)) ofile = "";
    // XSim 2018.1 needs a settle delta after plusargs before reading bound values.
    #1;
    $readmemh(ifile, imem);
    $readmemh(efile, expmem);
    $readmemh(rfile, errmem);
    fdo = $fopen(ofile, "w");
    if (fdo == 0) begin
      $display("FAIL tile_stream N=%0d cannot open output", N);
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    in_valid = 1;
    q = imem[0][8*N-1:0];
    k = imem[0][16*N-1:8*N];
    for (e = 0; e <= NB + 2 + N + 1; e = e + 1) begin
      @(posedge clk);
      #1;
      if (row_valid !== 1'b0 && row_valid !== 1'b1) bad("row_valid unknown");
      expvalid = 1'b0;
      b = 0; r = 0;
      if (e >= 35) begin
        b = (e - 35) / 32;
        r = (e - 35) % 32;
        if (b < NB4 && r < N) expvalid = 1'b1;
      end
      if (expvalid) begin
        if (row_valid !== 1'b1) bad("missing row_valid");
        else begin
          if (first_row < 0) first_row = e;
          last_row = e;
          rowcount = rowcount + 1;
          if (row_id !== r[2:0]) bad("row_id mismatch");
          if ((^row_sum) === 1'bx) bad("row_sum has X/Z while valid");
          if ((^row_err) === 1'bx) bad("row_err has X/Z while valid");
          if (row_err !== errmem[b*N+r]) bad("row_err mismatch");
          $fwrite(fdo, "%04d %0d %0x", b, row_id, row_err);
          for (c = 0; c < N; c = c + 1) begin
            expidx = (b*N + r)*N + c;
            expsum = expmem[expidx];
            if (row_sum[42*c +: 42] !== expsum) begin
              bad("row_sum column mismatch");
              if (errors <= 10)
                $display("  col=%0d exp=%011x act=%011x", c, expsum, row_sum[42*c +: 42]);
            end
            $fwrite(fdo, " %011x", row_sum[42*c +: 42]);
          end
          $fwrite(fdo, "\n");
          checks = checks + N;
        end
      end else begin
        if (row_valid !== 1'b0) bad("unexpected row_valid");
      end
      @(negedge clk);
      if (e + 1 < NB) begin
        in_valid = 1;
        q = imem[e+1][8*N-1:0];
        k = imem[e+1][16*N-1:8*N];
      end else begin
        in_valid = 0; q = 0; k = 0;
      end
    end
    $fclose(fdo);
    if (rowcount != NROWS) bad("row count");
    if (checks != NROWS*N) bad("score check count");
    if (first_row != 35 || last_row != NB + 2 + N) bad("first/last row edge");
    if (errors == 0 && rowcount == NROWS && checks == NROWS*N &&
        first_row == 35 && last_row == NB + 2 + N)
      $display("PASS tile_stream N=%0d blocks=%0d rows=%0d scores=%0d first_row_edge=%0d last_row_edge=%0d total_edges=%0d latency_from_32nd_to_row0=4 row_stride=1 block_ii=32 errors=0",
        N, NB4, rowcount, checks, first_row, last_row, last_row + 1);
    else
      $display("FAIL tile_stream N=%0d blocks=%0d rows=%0d scores=%0d first_row_edge=%0d last_row_edge=%0d errors=%0d",
        N, NB4, rowcount, checks, first_row, last_row, errors);
    $finish;
  end
endmodule
