`timescale 1ns/1ps
// Four clock-enabled stages. No precision change. Whole row stalls together.
module opt_exp_lane #(parameter E=0)(input clk,ce,input [36:0] d,output reg [15:0] z);
 generate if(E==0) begin: lut
   reg [27:0] num;
   reg high,high2;
   reg [7:0] idx;
   wire [15:0] val;
   reg [15:0] val3;
   exp_rom_lut rom(.addr(idx),.data(val));
   always @(posedge clk) if(ce)begin
     high<=d>37'd524288;
     num<={d[19:0],8'd0}-{8'd0,d[19:0]};
     idx<=num[26:19]+{7'd0,num[18]&&((|num[17:0])||num[19])}; high2<=high;
     val3<=high2?16'd0:val; z<=val3;
   end
 end else begin: b2
   (* use_dsp = "no" *) reg [36:0] prod;
   reg high;reg [12:0] t;reg [15:0] v;reg [4:0] k;
   wire [15:0] val;
   exp_rom_base2 rom(.addr(t[7:0]),.data(val));
   // 16 fractional bits appended, guard and sticky below quotient.
   wire [31:0] shift={v,16'd0}>>k;
   always @(posedge clk)if(ce)begin
     high<=|d[36:20];prod<=d[19:0]*17'd94548;
     t<=high?13'd8191:prod[36:24]+{12'd0,prod[23]&&((|prod[22:0])||prod[24])};
     k<=t[12:8];v<=val;
     z<=k>=17?16'd0:shift[31:16]+{15'd0,shift[15]&&((|shift[14:0])||shift[16])};
   end
 end endgenerate
endmodule
