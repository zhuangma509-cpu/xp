`timescale 1ns/1ps
// Shared black-box checker. Select exactly one of QUANT, MUL, DOT, QK.
// Prepare stimulus while clock low. Check settled outputs after the active edge.
// No reference arithmetic or DUT hierarchy access in this testbench.
module tb_units;
  reg clk=0;
  reg [44:0] drive=0;
  wire rst_n,ce,in_valid,in_first,in_last;
  wire [7:0] in_tag;
  wire [15:0] a,b;
  assign {rst_n,ce,in_valid,in_first,in_last,in_tag,a,b}=drive;
  wire out_valid,out_nan,out_last,out_inexact;
  wire [7:0] out_tag;
  wire signed [41:0] out_sum;
  wire [53:0] seen={out_valid,out_inexact,out_nan,out_last,out_tag,out_sum};
`ifdef QUANT
  wire [7:0] fp;
  assign {out_nan,out_last,out_tag}=10'b0;
  assign out_sum={34'b0,fp};
  fp8_quant dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),.in_uq(a),
    .out_valid(out_valid),.out_fp(fp),.out_inexact(out_inexact));
`elsif MUL
  wire signed [36:0] product;
  assign {out_inexact,out_last,out_tag}=10'b0;
  assign out_sum={{5{product[36]}},product};
  fp8_mul dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),.in_a(a[7:0]),.in_b(b[7:0]),
    .out_valid(out_valid),.out_prod(product),.out_nan(out_nan));
`elsif DOT
  assign out_inexact=0;
  fp8_dot dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),.in_a(a[7:0]),.in_b(b[7:0]),
    .in_tag(in_tag),.in_first(in_first),.in_last(in_last),.out_valid(out_valid),
    .out_sum(out_sum),.out_nan(out_nan),.out_tag(out_tag),.out_last(out_last));
`elsif QK
  fp8_qk dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),.in_a(a),.in_b(b),
    .in_tag(in_tag),.in_first(in_first),.in_last(in_last),.out_valid(out_valid),
    .out_sum(out_sum),.out_nan(out_nan),.out_tag(out_tag),.out_last(out_last),.out_inexact(out_inexact));
`else
  initial $fatal(1,"FAIL missing DUT selection");
`endif
  reg [53:0] expect_now;
  integer src, dst, count, i, fresh, held, invalid;
  initial begin
    src=$fopen("cycles.mem","r");
    dst=$fopen("actual.mem","w");
    if (!src || !dst || !$value$plusargs("N=%d",count) || count<1) $fatal(1,"FAIL opening files");
    fresh=0; held=0; invalid=0;
    // Also allow a glbl startup period for functional netlist replay.
    repeat (12) begin #7 clk=1; #7 clk=0; end
    for (i=0; i<count; i=i+1) begin
      if ($fscanf(src,"%h %h",drive,expect_now)!=2 || (^{drive,expect_now})===1'bx)
        $fatal(1,"FAIL malformed vector cycle=%0d",i);
      #7 clk=1;
      #3;
      if (out_valid !== expect_now[53] || (expect_now[53] && seen !== expect_now))
        $fatal(1,"FAIL mismatch cycle=%0d drive=%012h expected=%014h got=%014h",i,drive,expect_now,seen);
      if (out_valid) begin
        $fdisplay(dst,"%0d %014h",i,seen);
        if (ce) fresh=fresh+1;
        else held=held+1;
      end else invalid=invalid+1;
      #4 clk=0;
    end
    if ($fscanf(src,"%h",drive)==1) $fatal(1,"FAIL extra stimulus");
    $fclose(src); $fclose(dst);
    $display("PASS cycles=%0d fresh=%0d held=%0d invalid=%0d",count,fresh,held,invalid);
    $finish;
  end
endmodule
