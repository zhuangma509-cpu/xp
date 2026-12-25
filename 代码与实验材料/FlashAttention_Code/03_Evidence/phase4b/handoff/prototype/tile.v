// N=4 or 8. Stream one Q column and one K column per accepted beat.
// Automatic row drain: row_valid high N cycles. No output backpressure.
module tile #(parameter integer N=8)(
 input wire clk,rst_n,in_valid,
 input wire [8*N-1:0] q,k,
 output reg row_valid,output reg [2:0] row_id,
 output reg [42*N-1:0] row_sum, output reg [N-1:0] row_err);
 wire [42*N-1:0] sums [0:N-1];
 wire [N-1:0] errors [0:N-1];
 wire [N*N-1:0] v;
 genvar r,c;
 generate for(r=0;r<N;r=r+1) begin:rows
  for(c=0;c<N;c=c+1) begin:cols
   dot8 #(1) pe(clk,rst_n,in_valid,q[8*r+:8],k[8*c+:8],
     v[r*N+c],errors[r][c],sums[r][42*c+:42]);
  end
 end endgenerate
 reg [2:0] idx;
 wire [2:0] sel=v[0]?3'b0:idx;
 always @(posedge clk) begin
   if(!rst_n) begin idx<=0;row_valid<=0;row_id<=0;row_sum<=0;row_err<=0;end
   else begin
     row_valid<=v[0]||(|idx);
     if(v[0]||(|idx)) begin
       row_sum<=sums[sel[(N==4?1:2):0]];row_err<=errors[sel[(N==4?1:2):0]];row_id<=sel;
       idx<=({29'b0,sel}==N-1)?3'd0:sel+1'b1;
     end
   end
 end
endmodule
