`timescale 1ps/1ps
`celldefine
module ordinary(input I, output O);
 assign O=I;
 specify
    (I=>O)=(47,47);
 endspecify
endmodule
module timechecker(input D, C, output reg Q);
 reg note;
 always @(posedge C) Q<=D;
 specify
   $period(posedge C,1000,note);
   $width(posedge C,500,0,note);
   $width(negedge C,500,0,note);
   $setup(posedge D,posedge C,300,note);
   $hold(posedge C,negedge D,250,note);
 endspecify
endmodule
`endcelldefine
module cascade(input d, output y);
 wire tap;
 ordinary src(.I(d),.O(tap));
 ordinary sink(.I(tap),.O(y));
endmodule
module check;
 reg d=0, sk=0, ck=0; wire y,q;
 cascade dut(.d(d),.y(y));
 timechecker negatives(sk,ck,q);
`ifdef BACK
 initial $sdf_annotate("sample.sdf",dut);
`endif
 always @(dut.tap) if ($time>2000) $display("TAP %0t %b",$time,dut.tap);
 always @(y) if ($time>2000) $display("ENDPOINT %0t %b",$time,y);
 always @(q) if ($time>2000) $display("FF %0t %b",$time,q);
 initial begin
   #5000 d=1; #5000 d=0; #5000 d=1; #5000 d=0;
   #5000 sk=1; #200 ck=1; #130 sk=0; #70 ck=0; #200 ck=1; #2500 ck=0;
   #2000 $display("ORDINARY_END"); $finish;
 end
endmodule
