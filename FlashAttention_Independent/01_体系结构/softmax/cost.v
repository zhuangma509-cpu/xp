// Independent cut points for coarse same-tool estimates, not integrated RTL.
// Expose all outputs to keep the arithmetic, routing and storage visible.
module reduce_base(input clk, input ce, input [127:0] p,output reg [18:0] ps);
    reg [18:0] tmp;
    integer j;
    always @* begin
        tmp = 0;
        for (j=0;j<8;j=j+1) tmp=tmp+p[j*16+:16];
    end
    always @(posedge clk) if (ce) ps<=tmp;
endmodule

module reduce_extra(
    input clk,input [4:0] job,input [127:0] rhs,
    input sv,input sk,input sq,input [2:0] sr,input [15:0] a,
    input is_red,input pop,input label_q,input label_k,input [2:0] row,
    input [18:0] sum_from_column_zero,
    output [127:0] routed,output red,output [4:0] pv_number,output [1:0] rb,
    output [15:0] duplicate_alpha,output write_d,output write_pv,
    output [3:0] d_address,output [18:0] sum
);
    // Jobs Q0..3, R0/1, V0/1, R2/3, V2..15. V number = job-6 or job-8.
    assign red=(job>=4 && job<=5) || (job>=8 && job<=9);
    assign pv_number=job-(job<8 ? 5'd6 : 5'd8);
    assign rb={job>=8,job[0]};
    assign routed=red?128'd1:rhs;
    assign sum=sum_from_column_zero;
    assign write_d=pop && is_red && label_k;
    assign write_pv=pop && !is_red;
    assign d_address={label_q,row};
    // Keep the original read for 'take'; provide a second one for D.
    reg [15:0] copy[0:15];
    always @(posedge clk) if (sv && sk) copy[{sq,sr}]<=a;
    assign duplicate_alpha=copy[d_address];
endmodule
