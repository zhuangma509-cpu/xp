module bench(input wire clk,rst_n,v,input wire [15:0] x,input wire [7:0] a,b,
output wire [7:0] code,output wire cv,output wire [2:0] ov,err,
output wire [41:0] s0,s1,s2);
 enc8 u(clk,rst_n,v,x,cv,code);
 dot8 #(0) d0(clk,rst_n,v,a,b,ov[0],err[0],s0);
 dot8 #(1) d1(clk,rst_n,v,a,b,ov[1],err[1],s1);
 dot8 #(2) d2(clk,rst_n,v,a,b,ov[2],err[2],s2);
endmodule
