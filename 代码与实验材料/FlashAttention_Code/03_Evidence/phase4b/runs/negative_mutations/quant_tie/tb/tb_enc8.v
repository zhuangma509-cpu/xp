`timescale 1ns/1ps
module tb_enc8;
  localparam MAXN = 400000;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [15:0] x = 0;
  wire out_valid;
  wire [7:0] code;
  reg [15:0] mem [0:MAXN-1];
  reg [7:0] exp [0:MAXN-1];
  reg [1023:0] infile, expfile, outfile;
  integer n = 0, e, errors, checks, outcount, firstv, lastv, fdout;

  enc8 dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .x(x),
           .out_valid(out_valid), .code(code));

  always #5 clk = ~clk;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 10)
        $display("MISMATCH edge=%0d %0s out_valid=%b code=%02x in_valid=%b", e, why, out_valid, code, in_valid);
    end
  endtask

  initial begin
    errors = 0; checks = 0; outcount = 0; firstv = -1; lastv = -1;
    if (!$value$plusargs("N=%d", n)) n = 0;
    if (!$value$plusargs("IN=%s", infile)) infile = "";
    if (!$value$plusargs("EXP=%s", expfile)) expfile = "";
    if (!$value$plusargs("OUT=%s", outfile)) outfile = "";
    // XSim 2018.1 needs a settle delta after plusargs before reading bound values.
    #1;
    if (n <= 0 || n > MAXN) begin
      $display("FAIL enc8 bad N=%0d", n);
      $finish;
    end
    $readmemh(infile, mem);
    $readmemh(expfile, exp);
    fdout = $fopen(outfile, "w");
    if (fdout == 0) begin
      $display("FAIL enc8 cannot open output");
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    // Drive sample 0 before captured edge 0.
    in_valid = 1; x = mem[0];
    for (e = 0; e <= n + 1; e = e + 1) begin
      @(posedge clk);
      #1;
      if (out_valid !== 1'b0 && out_valid !== 1'b1) bad("out_valid unknown");
      if (e >= 1 && e <= n) begin
        if (out_valid !== 1'b1) bad("missing out_valid");
        else begin
          if (firstv < 0) firstv = e;
          lastv = e;
          outcount = outcount + 1;
          if ((^code) === 1'bx) bad("code has X/Z while valid");
          if (code !== exp[e-1]) bad("code mismatch");
          $fdisplay(fdout, "%02x", code);
          checks = checks + 1;
        end
      end else begin
        if (out_valid !== 1'b0) bad("unexpected out_valid");
      end
      @(negedge clk);
      if (e + 1 < n) begin
        in_valid = 1; x = mem[e+1];
      end else begin
        in_valid = 0; x = 0;
      end
    end
    // Synchronous active-low reset check: no valid output after reset.
    rst_n = 0; in_valid = 1; x = 16'h1234;
    @(posedge clk); #1;
    if (out_valid !== 1'b0 || code !== 8'h00) bad("reset output not cleared");
    @(negedge clk); rst_n = 1; in_valid = 0; x = 0;
    @(posedge clk); #1;
    if (out_valid !== 1'b0) bad("out_valid after reset release");
    $fclose(fdout);
    if (checks != n) bad("check count");
    if (outcount != n) bad("output count");
    if (firstv != 1 || lastv != n) bad("latency/beat position");
    if (errors == 0 && checks == n && outcount == n)
      $display("PASS enc8 n=%0d checks=%0d outputs=%0d first_valid_edge=%0d last_valid_edge=%0d latency=1 errors=0", n, checks, outcount, firstv, lastv);
    else
      $display("FAIL enc8 n=%0d checks=%0d outputs=%0d first_valid_edge=%0d last_valid_edge=%0d errors=%0d", n, checks, outcount, firstv, lastv, errors);
    $finish;
  end
endmodule
