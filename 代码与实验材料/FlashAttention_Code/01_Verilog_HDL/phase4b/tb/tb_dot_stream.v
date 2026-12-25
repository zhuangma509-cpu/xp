`timescale 1ns/1ps
`ifndef DOTMODE
 `define DOTMODE 1
`endif
`ifndef NBEATS
 `define NBEATS 32
`endif
module tb_dot_stream;
  localparam integer MODE = `DOTMODE;
  localparam integer NB = `NBEATS;
  localparam integer ND = NB / 32;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [7:0] a = 0;
  reg [7:0] b = 0;
  wire out_valid;
  wire invalid;
  wire signed [41:0] sum;

  reg [15:0] pmem [0:NB-1];
  reg [41:0] expmem [0:ND-1];
  reg invmem [0:ND-1];
  reg [1023:0] pfile, efile, ifile, ofile, rfile;
  integer e, k, errors, checks, outcount, errcount, fdo, fdr;
  integer first_out, last_out;

  dot8 #(.MODE(MODE)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
    .a(a), .b(b), .out_valid(out_valid), .invalid(invalid), .sum(sum));

  always #5 clk = ~clk;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 10)
        $display("MISMATCH mode=%0d edge=%0d dot=%0d %0s exp_sum=%011x exp_inv=%b act_sum=%011x act_inv=%b out_valid=%b a=%02x b=%02x",
          MODE, e, k, why, expmem[k], invmem[k], sum, invalid, out_valid, a, b);
    end
  endtask

  initial begin
    errors = 0; checks = 0; outcount = 0; errcount = 0;
    first_out = -1; last_out = -1;
    if (!$value$plusargs("PAIRS=%s", pfile)) pfile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    if (!$value$plusargs("INV=%s", ifile)) ifile = "";
    if (!$value$plusargs("OUT=%s", ofile)) ofile = "";
    if (!$value$plusargs("ERROUT=%s", rfile)) rfile = "";
    // XSim 2018.1 needs a settle delta after plusargs before reading bound values.
    #1;
    $readmemh(pfile, pmem);
    $readmemh(efile, expmem);
    $readmemh(ifile, invmem);
    fdo = $fopen(ofile, "w");
    fdr = $fopen(rfile, "w");
    if (fdo == 0 || fdr == 0) begin
      $display("FAIL dot_stream cannot open output mode=%0d", MODE);
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    in_valid = 1; a = pmem[0][15:8]; b = pmem[0][7:0];
    for (e = 0; e <= NB + 2; e = e + 1) begin
      @(posedge clk);
      #1;
      if (out_valid !== 1'b0 && out_valid !== 1'b1) bad("out_valid unknown");
      if (invalid !== 1'b0 && invalid !== 1'b1) bad("invalid unknown");
      if (e >= 34 && ((e - 34) % 32) == 0 && ((e - 34) / 32) < ND) begin
        k = (e - 34) / 32;
        if (out_valid !== 1'b1) bad("missing out_valid");
        else begin
          if (first_out < 0) first_out = e;
          last_out = e;
          outcount = outcount + 1;
          if ((^sum) === 1'bx) bad("sum has X/Z while valid");
          if (invalid !== invmem[k]) bad("invalid mismatch");
          if (invmem[k]) begin
            errcount = errcount + 1;
            if (sum !== 42'd0) bad("NaN transaction sum not zero");
          end else if (sum !== expmem[k]) bad("sum mismatch");
          $fdisplay(fdo, "%011x", sum);
          $fdisplay(fdr, "%0d", invalid);
          checks = checks + 1;
        end
      end else begin
        if (out_valid !== 1'b0) bad("unexpected out_valid");
        if (invalid !== 1'b0) bad("invalid asserted without output");
      end
      @(negedge clk);
      if (e + 1 < NB) begin
        in_valid = 1; a = pmem[e+1][15:8]; b = pmem[e+1][7:0];
      end else begin
        in_valid = 0; a = 0; b = 0;
      end
    end
    // One more idle edge to ensure no trailing valid.
    @(posedge clk); #1;
    if (out_valid !== 1'b0 || invalid !== 1'b0) bad("trailing output after drain");
    $fclose(fdo); $fclose(fdr);
    if (checks != ND) bad("check count");
    if (outcount != ND) bad("output count");
    if (first_out != 34 || last_out != ND*32 + 2) bad("first/last output edge");
    if (errors == 0 && checks == ND && outcount == ND && first_out == 34 && last_out == ND*32+2)
      $display("PASS dot_stream mode=%0d dots=%0d beats=%0d checks=%0d outputs=%0d invalid_outputs=%0d first_out_edge=%0d last_out_edge=%0d steady_ii=32 latency_from_32nd=3 errors=0",
        MODE, ND, NB, checks, outcount, errcount, first_out, last_out);
    else
      $display("FAIL dot_stream mode=%0d dots=%0d beats=%0d checks=%0d outputs=%0d first_out_edge=%0d last_out_edge=%0d errors=%0d",
        MODE, ND, NB, checks, outcount, first_out, last_out, errors);
    $finish;
  end
endmodule
