`timescale 1ns/1ps
// Proposed combinational adapter before satdiv. The four lanes share D.
// Only when the 16 scores tie is {D0,D1,A} at its unique maximum.
module equal_fix(input [99:0] c, input [20:0] d, output [139:0] u, output [20:0] den);
    wire equal=(d==21'd1048560);
    assign den=equal ? 21'd1048576 : d;
    for(genvar j=0;j<4;j=j+1) begin : correct
        wire [24:0] x=c[j*25+:25];
        wire [9:0] corr={1'b0,x[24:16]}+{5'd0,x[4:0]}+10'd16;
        wire [19:0] sum=x[24:5]+{15'd0,corr[9:5]};
        assign u[35*j+:35]=equal ? {sum,15'd0} : {x,10'd0};
    end
endmodule
