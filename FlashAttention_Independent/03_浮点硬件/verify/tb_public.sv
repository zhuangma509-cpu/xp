`timescale 1ns/1ps
// Only public Q and K, streamed without bubbles. Input words are big-endian.
// The driver checks all valid slots and rejects X/Z before emitting raw 64-bit samples.
// The Python reader then compares every output field including tags and flags.
module tb_public;
  reg clk=0, rst_n=0, in_valid=0, in_first, in_last;
  reg [7:0] in_tag;
  reg [15:0] in_a, in_b;
  wire out_valid, out_last, out_nan, out_inexact;
  wire [7:0] out_tag;
  wire signed [41:0] out_sum;
  fp8_qk dut(.clk(clk), .rst_n(rst_n), .ce(1'b1), .in_valid(in_valid),
    .in_a(in_a), .in_b(in_b), .in_first(in_first), .in_last(in_last), .in_tag(in_tag),
    .out_valid(out_valid), .out_sum(out_sum), .out_tag(out_tag), .out_last(out_last),
    .out_nan(out_nan), .out_inexact(out_inexact));
  wire [63:0] packed_out={11'd0, out_inexact, out_nan, out_last, out_tag, out_sum};
  reg [15:0] words [0:1023];
  integer src, dst, n, offset, step, index, dim, emitted=0;
  initial begin
    if (!$value$plusargs("N=%d", n) || !$value$plusargs("OFFSET=%d", offset) || n<=0)
      $fatal(1, "FAIL missing public shard config");
    src=$fopen("qk.u16be","rb");
    dst=$fopen("actual.u64le","wb");
    if (!src || !dst) $fatal(1,"FAIL opening files");
    #5 clk=1; #1;
    if (out_valid !== 0) $fatal(1,"FAIL reset");
    #4 clk=0;
    rst_n=1;
    // Five enabled edges inclusive, so the first output is observed at step 4.
    for (step=0; step<n*8192+5; step=step+1) begin
      in_valid=(step<n*8192);
      if (in_valid) begin
        if (step%8192==0 && $fread(words,src)!=2048)
          $fatal(1,"FAIL missing frame step=%0d",step);
        dim=step%32;
        index=(step/32)%256;
        in_first=dim==0;
        in_last=dim==31;
        in_a=words[32*(index/16)+dim];
        in_b=words[512+32*(index%16)+dim];
        in_tag=(offset+step/8192)*37+index;
      end
      #5 clk=1; #1;
      if (out_valid !== (step>=4 && step<n*8192+4))
        $fatal(1,"FAIL valid step=%0d out_valid=%b",step,out_valid);
      if (out_valid) begin
        if ((^packed_out) === 1'bx)
          $fatal(1,"FAIL X/Z step=%0d out=%h",step,packed_out);
        $fwrite(dst,"%u",packed_out);
        emitted=emitted+1;
      end
      #4 clk=0;
    end
    if ($fgetc(src)!=-1 || emitted!=8192*n) $fatal(1,"FAIL count");
    $fclose(src); $fclose(dst);
    $display("PASS public offset=%0d frames=%0d valid_samples=%0d",offset,n,emitted);
    $finish;
  end
endmodule
