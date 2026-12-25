`timescale 1ns/1ps
`ifndef DOTMODE
 `define DOTMODE 1
`endif
// Per-sample dot combo test: 256 dots = 16x16, one Q row x one K row per dot.
// PACE=0 continuous, PACE=1 shared fixed bubble trace (cycle-indexed).
module tb_dot_combo;
  localparam integer MODE = `DOTMODE;
  localparam integer ND = 256;
  localparam integer NB = ND * 32;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [7:0] a = 0, b = 0;
  wire out_valid, invalid;
  wire signed [41:0] sum;

  reg [15:0] pmem [0:NB-1];
  reg [41:0] expmem [0:ND-1];
  reg invmem [0:ND-1];
  reg [1023:0] pfile, efile, ifile, tfile;
  integer fdo, cyc, beat, errors, checks, outcount, first_out, last_out;
  integer pace, sched_cycle, sched_dot, last_out_cycle, done;

  dot8 #(.MODE(MODE)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
    .a(a), .b(b), .out_valid(out_valid), .invalid(invalid), .sum(sum));

  always #5 clk = ~clk;

  function automatic integer pace_ok(input integer c);
    begin
      if (pace == 0) pace_ok = 1;
      else pace_ok = (((c % 11) != 3) && ((c % 11) != 4) && ((c % 11) != 9) &&
                      ((c % 7) != 2)) ? 1 : 0;
    end
  endfunction

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 10)
        $display("MISMATCH mode=%0d pace=%0d cyc=%0d beat=%0d %0s out_valid=%b invalid=%b sum=%011x",
          MODE, pace, cyc, beat, why, out_valid, invalid, sum);
    end
  endtask

  initial begin
    errors = 0; checks = 0; outcount = 0; first_out = -1; last_out = -1;
    sched_cycle = -1; sched_dot = -1; last_out_cycle = -1; done = 0;
    if (!$value$plusargs("PAIRS=%s", pfile)) pfile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    if (!$value$plusargs("INV=%s", ifile)) ifile = "";
    if (!$value$plusargs("TRACE=%s", tfile)) tfile = "";
    if (!$value$plusargs("PACE=%d", pace)) pace = 0;
    #1;
    $readmemh(pfile, pmem);
    $readmemh(efile, expmem);
    $readmemh(ifile, invmem);
    fdo = $fopen(tfile, "w");
    if (fdo == 0) begin
      $display("FAIL dot_combo mode=%0d cannot open trace", MODE);
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    cyc = 0; beat = 0;
    if (pace_ok(0)) begin
      in_valid = 1; a = pmem[0][15:8]; b = pmem[0][7:0];
    end else begin
      in_valid = 0; a = 0; b = 0;
    end
    while (!done) begin
      @(posedge clk);
      if (in_valid) begin
        if ((beat % 32) == 31) begin
          sched_cycle = cyc + 3;
          sched_dot = beat / 32;
        end
        beat = beat + 1;
      end
      #1;
      if (out_valid !== 1'b0 && out_valid !== 1'b1) bad("out_valid unknown");
      if (invalid !== 1'b0 && invalid !== 1'b1) bad("invalid unknown");
      $fdisplay(fdo, "%0d %0d %0d %011x", cyc, out_valid, invalid, sum);
      if (cyc == sched_cycle) begin
        if (out_valid !== 1'b1) bad("missing out_valid");
        else begin
          if (first_out < 0) first_out = cyc;
          last_out = cyc; last_out_cycle = cyc;
          outcount = outcount + 1;
          if ((^sum) === 1'bx) bad("sum has X/Z while valid");
          if (invalid !== invmem[sched_dot]) bad("invalid mismatch");
          if (invmem[sched_dot]) begin
            if (sum !== 42'd0) bad("NaN transaction sum not zero");
          end else if (sum !== expmem[sched_dot]) bad("sum mismatch");
          checks = checks + 1;
        end
        sched_cycle = -1;
      end else begin
        if (out_valid !== 1'b0) bad("unexpected out_valid");
        if (invalid !== 1'b0) bad("invalid without out_valid");
      end
      if (beat >= NB && sched_cycle < 0 && last_out_cycle >= 0 &&
          cyc >= last_out_cycle + 3) done = 1;
      if (!done) begin
        @(negedge clk);
        cyc = cyc + 1;
        if (beat < NB && pace_ok(cyc)) begin
          in_valid = 1; a = pmem[beat][15:8]; b = pmem[beat][7:0];
        end else begin
          in_valid = 0; a = 0; b = 0;
        end
      end
    end
    $fclose(fdo);
    if (checks != ND) bad("check count");
    if (outcount != ND) bad("output count");
    if (errors == 0 && checks == ND && outcount == ND)
      $display("PASS dot_combo mode=%0d pace=%0d dots=%0d outputs=%0d checks=%0d first_out_edge=%0d last_out_edge=%0d errors=0 total_cycles=%0d",
        MODE, pace, ND, outcount, checks, first_out, last_out, cyc + 1);
    else
      $display("FAIL dot_combo mode=%0d pace=%0d dots=%0d outputs=%0d checks=%0d first_out_edge=%0d last_out_edge=%0d errors=%0d total_cycles=%0d",
        MODE, pace, ND, outcount, checks, first_out, last_out, errors, cyc + 1);
    $finish;
  end
endmodule
