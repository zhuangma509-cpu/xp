`timescale 1ns/1ps
// Independent mathematical / and % reference, with explicit 37-bit numerators.
module check_nr;
   parameter LAT=8;
   reg clk=0,ce=0;
   reg [34:0] u;
   reg [20:0] d;
   wire [15:0] y;
   satdiv dut(clk,ce,u,d,y);
   reg [15:0] expected[0:LAT-1];
   reg [34:0] src[0:LAT-1];
   reg [20:0] div[0:LAT-1];
   integer id=0,count=0,stalled=0,hit=0,tie=0,clip=0,plus=0,checked=0;
   reg [15:0] held;
   integer i,j;
   reg [63:0] seed=64'hcafe9a22bc122375;
   reg [36:0] n,q,r,v;
   task automatic stim(input [34:0] a,input [20:0] b,input bit ena);
     integer k;
     begin
       #1;u=a;d=b;ce=ena;held=y;
       n={1'b0,a,1'b0};q=n/b;r=n%b;
       if(ena) begin
         for(k=LAT-1;k>0;k=k-1) begin
            expected[k]=expected[k-1]; src[k]=src[k-1]; div[k]=div[k-1];
         end
         if(2*r==b) tie=tie+1;
         if(2*r>b || (2*r==b && q[0])) begin
            if(q==65535)plus=plus+1;
            q=q+1;
         end
         if(q>=65536)clip=clip+1;
         expected[0]=(q>65535)?65535:q; src[0]=a; div[0]=b;
         count=count+1;
       end
       #1;clk=1;#1;
       if(!ena)begin stalled=stalled+1; if(y!==held)$fatal(1,"CE");end
       if(count>=LAT && ena) begin
          if(y!==expected[LAT-1])$fatal(1,"N/2=%d D=%d target=%d actual=%d",src[LAT-1],div[LAT-1],expected[LAT-1],y);
          checked=checked+1;
       end
       clk=0;
     end
   endtask
   initial begin
     for(i=65535;i<=1048576;i=i+1) begin
       seed=seed*64'd6364136223846793005+64'd1442695040888963407;
       if(seed[8:4]==5'd1)stim(seed[34:0],i,0);
       case(i%8)
         0:v=37'd65535*i/2+i/4;
         1:v=37'd65535*i/2;
         2:v=37'd65536*i/2;
         3:v=seed[34:0];
         4:v=37'd65533*i/2+i/4;
         5:v=37'd32769*i/2+i/4;
         6:v=(seed[34:0]%(37'd32768*i));
         7:v=i/4;
       endcase
       stim(v[34:0],i,1);
     end
     for(i=0;i<15000;i=i+1) begin
        seed=seed*64'd6364136223846793005+64'd1442695040888963407;
        stim(seed[34:0],seed[60:40]|21'd1,1);
     end
     for(i=0;i<LAT-1;i=i+1)stim(0,65535,1);
     if(checked!=998042 || tie<=100 || plus==0 || stalled==0)$fatal(1,"coverage");
     $display("PASS stages=%d checked=%d stalls=%d ties=%d saturated=%d post_round_overflow=%d",LAT,checked,stalled,tie,clip,plus);
     $finish;
   end
endmodule
