`timescale 1ns/1ps
// Precompute one coefficient per completed denominator, never per column.
// A=d<<s in [2^20,2^21), s in [0,5], including d=65535 (wide model).
// R=min(2^17-1, floor(2^37/A)). At A=2^20, all 17 quotient bits are ones.
module row_recip(input wire clk,run,valid,input wire [3:0] row,
                 input wire [20:0] d,output wire done,
                 output wire [3:0] label,output wire [19:0] coeff);
    wire [2:0] s=d[20]?0:d[19]?1:d[18]?2:d[17]?3:d[16]?4:5;
    reg [20:0] a;
    reg [7:0] meta;
    always @(posedge clk) begin
        a<=d<<s;
        meta<={valid,row,s};
        if(!run) meta[7]<=0;
    end
    wire [20:0] div[0:17],res[0:17];
    wire [7:0] tag[0:17];
    wire [16:0] bits[0:17];
    assign tag[0]=meta;
    assign div[0]=a;
    assign bits[0]=0;
    assign res[0]=21'h100000;
    for(genvar i=0;i<17;i=i+1) begin: digit
        wire [21:0] twice={res[i],1'b0};
        wire yes=twice>={1'b0,div[i]};
        wire [20:0] r=yes ? twice-{1'b0,div[i]} : twice;
        wire [16:0] b={bits[i][15:0],yes};
        if(i%2==1 || i==16) begin: sampled
            reg [7:0] t;
            reg [16:0] q;
            reg [20:0] divisor,remainder;
            always @(posedge clk) begin
                t<=tag[i];
                if(!run) t[7]<=0;
                q<=b;
                divisor<=div[i];
                remainder<=r;
            end
            assign tag[i+1]=t;
            assign bits[i+1]=q;
            assign div[i+1]=divisor;
            assign res[i+1]=remainder;
        end else begin: combined
            assign tag[i+1]=tag[i];
            assign bits[i+1]=b;
            assign div[i+1]=div[i];
            assign res[i+1]=r;
        end
    end
    assign done=tag[17][7];
    assign label=tag[17][6:3];
    assign coeff={tag[17][2:0],bits[17]};
endmodule

// Four CE advances per half packet. The product/scale/feedback/residual
// registers are followed by parallel RNE thresholds on v and one output pack.
// A clipped N cannot use the truncated estimate; keep saturation separately.
module satdiv(input wire clk,ce,input wire [34:0] u,input wire [20:0] d,
              input wire [19:0] coeff,output wire [15:0] y);
    wire [36:0] n={1'b0,u,1'b0};
    reg [51:0] prod;
    reg [2:0] s;
    reg [36:0] n1,n2,n3;
    reg [20:0] d1,d2,d3,d4;
    reg sat1,sat2,sat3,sat4;
    reg [15:0] q2,q3,q4;
    reg [36:0] feedback;
    reg [21:0] triple3,triple4;
    reg [20:0] v;
    always @(posedge clk) if(ce) begin
        prod<=u*coeff[16:0];
        s<=coeff[19:17];
        n1<=n;
        d1<=d;
        sat1<=n>=({d,16'b0}-{16'b0,d});
        q2<=prod>>(6'd36-s);
        n2<=n1;
        d2<=d1;
        sat2<=sat1;
        q3<=q2;
        feedback<=q2*d2;
        n3<=n2;
        d3<=d2;
        triple3<={d2,1'b0}+{1'b0,d2};
        sat3<=sat2;
        q4<=q3;
        v<=n3-feedback;
        d4<=d3;
        triple4<=triple3;
        sat4<=sat3;
    end
    wire [21:0] twice={v,1'b0};
    wire plus1=(twice>d4) || ((twice==d4) && q4[0]);
    wire plus2=(twice>triple4) || ((twice==triple4) && !q4[0]);
    assign y=sat4 ? 16'hffff : q4+plus1+plus2;
endmodule
