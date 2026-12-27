`timescale 1ns/1ps
// The first accepted beat also carries the descriptor. Bubbles are allowed.
// tag[4:0] = {op,q_id,kv_id,f}, op=1 PV. Higher bits carry sequence.
module wave #(parameter integer DEPTH=25, TAG=12)(
 input wire clk, rst_n, in_valid, output wire in_ready,
 input wire [127:0] a,b, input wire [TAG-1:0] tag,
 output wire row_valid, input wire row_ready,
 output wire [295:0] data, output wire [TAG-1:0] out_tag, output wire [2:0] idx,
 input wire [127:0] b_odd
);
 localparam AW=$clog2(DEPTH), CW=$clog2(DEPTH+1);
 reg [CW-1:0] reserved, filled;
 reg [AW-1:0] rd,wr;
 reg [4:0] left;
 reg [TAG-1:0] desc;
 wire pop=row_valid && row_ready;
 assign in_ready=rst_n && ((left!=0) || reserved<=DEPTH-8);
 wire fire=in_ready && in_valid;
 wire launch=fire && left==0;
 wire finish=fire && left==1;

 // One control token per anti-diagonal, including multiplier and accumulator stages.
 reg [16:0] valid_q,first_q,last_q;
 reg [TAG-1:0] labels [0:16];
 integer n;
 always @(posedge clk) begin
   if (!rst_n) begin
     left<=0; valid_q<=0; first_q<=0; last_q<=0;
   end else begin
     if (launch) begin desc<=tag; left<=tag[4]?5'd7:5'd31; end
     else if(fire) left<=left-1'b1;
     valid_q<={valid_q[15:0],fire};
     first_q<={first_q[15:0],launch};
     last_q<={last_q[15:0],finish};
   end
   labels[0]<=launch?tag:desc;
   for(n=1;n<17;n=n+1) labels[n]<=labels[n-1];
 end

 // Equal stride in all lanes. Lane i first traverses i skew registers,
 // then eight adjacent PEs. As in main/rtl/phase2/pe.v the MAC is u16*u16 -> u37.
 wire [15:0] east [0:7][0:14], south [0:7][0:14];
 reg [36:0] acc [0:7][0:7];
 genvar i,j,d;
 generate
   for(i=0;i<8;i=i+1) begin: lane
     assign east[i][0]=a[i*16+:16];
     assign south[i][0]=b[i*16+:16];
     wire [15:0] alternate[0:14];
     assign alternate[0]=b_odd[16*i+:16];
     for(d=1;d<=i+7;d=d+1) begin: step
       (* DONT_TOUCH = "TRUE", SHREG_EXTRACT = "NO" *) reg [15:0] x,y;
       // The tag reaches the selector with the d-1 cycle old input.
       // In ordinary jobs the vertical path always uses the preceding PE.
       wire swap;
       if(((d==i+2)||(d==i+4)||(d==i+6))) begin: boundary
         assign swap=(labels[d-2][4:3]==2'b11);
       end else begin: contiguous
         assign swap=1'b0;
       end
       always @(posedge clk) begin
         x<=east[i][d-1];
         y<=swap ? alternate[d-1] : south[i][d-1];
       end
       if(d<i+6) begin: delay_other
         reg [15:0] alt;
         always @(posedge clk) alt<=swap ? south[i][d-1] : alternate[d-1];
         assign alternate[d]=alt;
       end else begin: no_second
         assign alternate[d]=0;
       end
       assign east[i][d]=x;
       assign south[i][d]=y;
     end
     for(j=0;j<8;j=j+1) begin: pe
       reg [31:0] prod;
       always @(posedge clk) begin
         prod<=east[i][i+j]*south[j][i+j];
         if(valid_q[i+j]) acc[i][j]<=(first_q[i+j]?37'd0:acc[i][j])+{5'b0,prod};
       end
     end
   end
 endgenerate

 // Last result is sampled from the old accumulator before the next first overwrites it.
 wire [295:0] aligned;
 generate
   for(j=0;j<8;j=j+1) begin: gather
     reg [36:0] selected;
     integer r;
     always @* begin
       selected=0;
       for(r=0;r<8;r=r+1)
         selected=selected | (acc[r][j] & {37{last_q[r+j+1]}});
     end
     wire [36:0] stage [0:7];
     assign stage[0]=selected;
     for(d=1;d<=7-j;d=d+1) begin: align
       reg [36:0] hold;
       always @(posedge clk) hold<=stage[d-1];
       assign stage[d]=hold;
     end
     assign aligned[37*j+:37]=stage[7-j];
   end
 endgenerate

 // Column 7 determines the aligned row and descriptor.
 reg push;
 reg [2:0] row_num;
 reg [TAG-1:0] row_tag;
 integer k;
 always @* begin
   push=0; row_num=0; row_tag=0;
   for(k=0;k<8;k=k+1)
     if(last_q[8+k]) begin
       push=1; row_num=k[2:0]; row_tag=labels[8+k];
     end
 end
 reg [295+TAG+3:0] fifo [0:DEPTH-1];
 // Empty FIFO may fall through. A stalled row is always put in the FIFO.
 wire pass=(filled==0) && push;
 wire put_fifo=push && !(pass && row_ready);
 wire get_fifo=pop && !pass;
 assign {out_tag,idx,data}=pass ? {row_tag,row_num,aligned} : fifo[rd];
 assign row_valid=rst_n && (filled!=0 || push);
 always @(posedge clk) begin
   if(!rst_n) begin reserved<=0; filled<=0; rd<=0; wr<=0; end
   else begin
     reserved<=reserved+(launch?8:0)-pop;
     filled<=filled+put_fifo-get_fifo;
     if(put_fifo) begin
       fifo[wr]<={row_tag,row_num,aligned};
       wr<=wr==DEPTH-1?0:wr+1'b1;
     end
     if(get_fifo) rd<=rd==DEPTH-1?0:rd+1'b1;
   end
 end
endmodule
