// Finite E4M3FN, invalid on either NaN. MODE 0 direct, 1 split, 2 expand.
module dot8 #(parameter integer MODE=1)(
 input wire clk,rst_n,in_valid, input wire [7:0] a,b,
 output reg out_valid,invalid, output reg signed [41:0] sum);
 wire [3:0] ma={|a[6:3],a[2:0]},mb={|b[6:3],b[2:0]};
 wire [3:0] ea=(|a[6:3])?a[6:3]-1'b1:0,eb=(|b[6:3])?b[6:3]-1'b1:0;
 wire [4:0] shift={1'b0,ea}+{1'b0,eb};
 reg [4:0] count;
 reg [2:0] valid,last,neg,bad;
 reg [35:0] aligned;
 generate if (MODE==2) begin:expand
   reg [17:0] x,y;
   reg [35:0] z;
   always @(posedge clk) begin
     x<={14'b0,ma}<<ea; y<={14'b0,mb}<<eb;
     z<=x*y; aligned<=z;
   end
 end else begin:narrow
   reg [7:0] p;
   reg [4:0] sh;
   always @(posedge clk) begin p<=ma*mb; sh<=shift; end
   if (MODE==1) begin:split
     reg [14:0] lo;
     reg [1:0] hi;
     always @(posedge clk) begin
       lo<={7'b0,p}<<sh[2:0]; hi<=sh[4:3];
       aligned<={21'b0,lo}<<{hi,3'b0};
     end
   end else begin:direct
     reg [35:0] tmp;
     always @(posedge clk) begin tmp<={28'b0,p}<<sh; aligned<=tmp; end
   end
 end endgenerate
 reg [41:0] acc;
 reg sticky;
 wire [41:0] mag={6'b0,aligned};
 wire [41:0] total=acc+(mag^{42{neg[2]}})+{41'b0,neg[2]};
 always @(posedge clk) begin
   if(!rst_n) begin
     count<=0; valid<=0; last<=0; bad<=0; neg<=0;
     acc<=0; sticky<=0; sum<=0; out_valid<=0; invalid<=0;
   end else begin
     valid<={valid[1:0],in_valid};
     last<={last[1:0],&count};
     neg<={neg[1:0],a[7]^b[7]};
     bad<={bad[1:0],(&a[6:0])|(&b[6:0])};
     if(in_valid) count<=count+1'b1;
     out_valid<=valid[2]&last[2]; invalid<=0;
     if(valid[2]) begin
       if(last[2]) begin
         sum<=(sticky|bad[2])?42'd0:total; invalid<=sticky|bad[2];
         acc<=0; sticky<=0;
       end else begin acc<=total; sticky<=sticky|bad[2]; end
     end
   end
 end
endmodule

// UQ8.8 to E4M3FN. Input grid is twice the subnormal quantum.
// For x>=8, significand (including hidden bit) is x >> (floor(log2(x))-3).
module enc8(input wire clk,rst_n,in_valid,input wire [15:0] x,
 output reg out_valid,output reg [7:0] code);
 integer i;
 reg [3:0] d;
 always @* begin
   d=0;
   for(i=4;i<16;i=i+1) if(x[i]) d=i[3:0]-4'd3;
 end
 reg [3:0] dr;
 reg [15:0] xr;
 reg vr;
 wire [15:0] norm=xr<<(4'd12-dr);
 wire up=norm[11] & (|norm[10:0]); // MUTATION: even-LSB tie now truncates
 wire [7:0] base={1'b0,dr,norm[14:12]}+8'd16;
 always @(posedge clk) begin
   if(!rst_n) begin vr<=0;out_valid<=0;code<=0;end
   else begin
     vr<=in_valid; out_valid<=vr;dr<=d;xr<=x;
     code<=(xr<8)?{4'b0,xr[2:0],1'b0}:base+{7'b0,up};
   end
 end
endmodule
