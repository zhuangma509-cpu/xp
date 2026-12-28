`timescale 1ns/1ps
// 16 CE advances. Double the full 35-bit U; compare against 65535*D before quotient truncation.
// D is positive whenever a transaction is valid. The comparator uses 37 bits.
module satdiv(input clk,ce,input [34:0] u,input [20:0] d,output [15:0] y);
    wire [36:0] n={1'b0,u,1'b0};
    wire [36:0] maxn={d,16'd0}-{16'd0,d};
    wire [36:0] work[0:16];
    wire [20:0] den[0:16];
    assign den[0]=d;
    assign work[0]=n>=maxn ? maxn:n;
    genvar i;
    generate for(i=0;i<16;i=i+1) begin: level
        wire [21:0] trial=work[i][36:15]-{1'b0,den[i]};
        wire bit_ok=work[i][36:15]>={1'b0,den[i]};
        reg [36:0] nw;
        reg [20:0] nd;
        always @(posedge clk) if(ce) begin
            nw<={bit_ok ? trial[20:0] : work[i][35:15],work[i][14:0],bit_ok};
            nd<=den[i];
        end
        assign work[i+1]=nw;
        assign den[i+1]=nd;
    end endgenerate
    wire [21:0] r2={work[16][36:16],1'b0};
    assign y=work[16][15:0]+((r2>den[16])||((r2==den[16])&&work[16][0]));
endmodule
