`timescale 1ns/1ps
// Delay the overflow flag independently of restoring arithmetic.
module satdiv(input clk,ce,input [34:0] u,input [20:0] d,output [15:0] y);
    wire [36:0] n={1'b0,u,1'b0};
    wire overflow[0:16];
    assign overflow[0]=n[36:16]>=d;
    wire [36:0] work[0:16];
    wire [20:0] den[0:16];
    assign den[0]=d;
    assign work[0]=n;
    // Bit i is one when iteration i ends in a CE register.
    localparam [15:0] PIPE_END=16'ha492;
    genvar i;
    generate for(i=0;i<16;i=i+1) begin: level
        wire [21:0] trial=work[i][36:15]-{1'b0,den[i]};
        wire bit_ok=work[i][36:15]>={1'b0,den[i]};
        wire [36:0] step_result={bit_ok ? trial[20:0] : work[i][35:15],work[i][14:0],bit_ok};
        if(PIPE_END[i]) begin: sampled
            reg ov;
            always @(posedge clk) if(ce) ov<=overflow[i];
            assign overflow[i+1]=ov;
            reg [36:0] nw;
            reg [20:0] nd;
            always @(posedge clk) if(ce) begin
                nw<=step_result;
                nd<=den[i];
            end
            assign work[i+1]=nw;
            assign den[i+1]=nd;
        end else begin: combined
            assign overflow[i+1]=overflow[i];
            assign work[i+1]=step_result;
            assign den[i+1]=den[i];
        end
    end endgenerate
    wire [21:0] r2={work[16][36:16],1'b0};
    wire up=(r2>den[16]) || ((r2==den[16]) && work[16][0]);
    wire [16:0] rounded={1'b0,work[16][15:0]}+up;
    assign y=(overflow[16] || rounded[16]) ? 16'hffff : rounded[15:0];
endmodule
