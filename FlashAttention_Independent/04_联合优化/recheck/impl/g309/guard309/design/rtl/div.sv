`timescale 1ns/1ps
// Wide with exact equal-score tie recovery, RNE and clamp.
// For non-overflow input, -D <= R < D. The next residual always fits
// signed 22 bits so the carry beyond bit 21 of the two's complement sum
// can be discarded. A negative R represents a true remainder R+D.
module satdiv(input clk,ce,input [34:0] u,input [20:0] d,output [15:0] y);
    localparam [15:0] PIPE_END=16'haaaa;
    wire [35:0] n={u,1'b0};
    wire [21:0] residue[0:16];
    wire [15:0] bits[0:16];
    wire [20:0] den[0:16];
    wire overflow[0:16];
    assign residue[0]={2'd0,n[35:16]};
    assign bits[0]=n[15:0];
    assign den[0]=d;
    assign overflow[0]=n[35:16]>=d;
    for(genvar i=0;i<16;i=i+1) begin : step
        wire sub=!residue[i][21];
        wire [21:0] delta={1'b0,den[i]} ^ {22{sub}};
        wire [21:0] next_r={residue[i][20:0],bits[i][15]}+delta+sub;
        wire [15:0] next_b={bits[i][14:0],~next_r[21]};
        if(PIPE_END[i]) begin : sampled
            reg [21:0] rr;
            reg [15:0] bb;
            reg [20:0] dd;
            reg ov;
            always @(posedge clk) if(ce) begin
                rr<=next_r; bb<=next_b; dd<=den[i]; ov<=overflow[i];
            end
            assign {residue[i+1],bits[i+1],den[i+1],overflow[i+1]}={rr,bb,dd,ov};
        end else begin : combinational
            assign {residue[i+1],bits[i+1],den[i+1],overflow[i+1]}={next_r,next_b,den[i],overflow[i]};
        end
    end
    // One further iteration is the guard bit. Its zero residual is an exact tie.
    wire sub_last=!residue[16][21];
    wire [21:0] guard_r={residue[16][20:0],1'b0}+({1'b0,den[16]} ^ {22{sub_last}})+sub_last;
    // Wide only. D=16*65535 certifies 16 equal QK scores.
    // There |2*rem-D| <= 4096 on an exact half, >=126974 otherwise.
    // The detector deliberately covers [-8192,8191] to use a common prefix.
    wire full_tie=(den[16]==21'd1048560) &&
                  ((~|guard_r[21:13]) || (&guard_r[21:13]));
    wire up=full_tie ? bits[16][0] : (!guard_r[21] && ((|guard_r) || bits[16][0]));
    wire [16:0] rounded={1'b0,bits[16]}+up;
    assign y=overflow[16] || rounded[16] ? 16'hffff : rounded[15:0];
endmodule
