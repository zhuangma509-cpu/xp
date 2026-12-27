`timescale 1ns/1ps
// Compare the external 8x8 tile contract only. Low lane is column/row 0.
module tb_array;
  reg clk=0;
  reg [268:0] drive=0;
  wire rst_n,ce,in_valid,in_first,in_last;
  wire [7:0] in_tag;
  wire [127:0] in_a,in_b;
  assign {rst_n,ce,in_valid,in_first,in_last,in_tag,in_a,in_b}=drive;
  wire out_valid;
  wire [7:0] out_tag;
  wire [2:0] out_row;
  wire [303:0] out_scores;
  wire [315:0] got={out_valid,out_tag,out_row,out_scores};
  fp8_qk8 dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),
    .in_first(in_first),.in_last(in_last),.in_tag(in_tag),.in_a(in_a),.in_b(in_b),
    .out_valid(out_valid),.out_row(out_row),.out_tag(out_tag),.out_scores(out_scores));

  integer i, n, src, dst, fresh=0, held=0;
  reg [315:0] expected;
  initial begin
    src=$fopen("cycles.mem","r");
    dst=$fopen("actual.mem","w");
    if (!src || !dst || !$value$plusargs("N=%d",n) || n<1) $fatal(1,"FAIL config");
    repeat(12) begin #7 clk=1; #7 clk=0; end
    for (i=0; i<n; i=i+1) begin
      if ($fscanf(src,"%h %h",drive,expected)!=2 || (^{expected,drive})===1'bx)
        $fatal(1,"FAIL input cycle=%0d",i);
      #7 clk=1; #3;
      if (out_valid !== expected[315] || (expected[315] && got !== expected))
        $fatal(1,"FAIL mismatch cycle=%0d expected=%079h got=%079h",i,expected,got);
      if (out_valid) begin
        $fdisplay(dst,"%0d %079h",i,got);
        if (ce) fresh=fresh+1;
        else held=held+1;
      end
      #4 clk=0;
    end
    if ($fscanf(src,"%h",drive)==1) $fatal(1,"FAIL extra input");
    $fclose(src); $fclose(dst);
    $display("PASS cycles=%0d fresh_rows=%0d held_rows=%0d",n,fresh,held);
    $finish;
  end
endmodule
