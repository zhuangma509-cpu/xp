`timescale 1ns/1ps
// Four exponent lanes. All scores are reconstructed 37-bit QK values.
// No stalls. Relative to capture of row 0 the four fetch regions are
// [3,18], [22,39], [40,55], [56,73]. Each second key block includes
// one alpha quad before each set of four rows.
module opt_sm #(parameter E=1)(
    input wire clk,rst_n,capture,
    input wire [4:0] cr,
    input wire [295:0] scores,
    output wire [3:0] rd,
    input wire [295:0] sd,
    output wire valid,
    output wire [2:0] row,
    output wire qtag,ktag,
    output wire [15:0] alpha,
    output wire [18:0] denom,
    output wire [127:0] weights
);
    function [36:0] mx(input [36:0] a,input [36:0] b);
        mx=(a>b) ? a : b;
    endfunction
    reg [36:0] pairs[0:3],halves[0:1],localmax;
    reg [36:0] m0[0:7],mf[0:7];
    reg [4:0] mr[0:2];
    reg [2:0] mv;
    integer i;
    always @(posedge clk) begin
        mv<=rst_n ? {mv[1:0],capture} : 3'b000;
        if(capture) begin
            mr[0]<=cr;
            for(i=0;i<4;i=i+1)
                pairs[i]<=mx(scores[74*i+:37],scores[74*i+37+:37]);
        end
        if(mv[0]) begin
            mr[1]<=mr[0];
            halves[0]<=mx(pairs[0],pairs[1]);
            halves[1]<=mx(pairs[2],pairs[3]);
        end
        if(mv[1]) begin
            mr[2]<=mr[1];
            localmax<=mx(halves[0],halves[1]);
        end
        if(rst_n && mv[2]) begin
            if(!mr[2][3]) m0[mr[2][2:0]]<=localmax;
            mf[mr[2][2:0]]<=mr[2][3] ? mx(m0[mr[2][2:0]],localmax) : localmax;
        end
    end
    reg [6:0] age;
    reg [1:0] block_id;
    reg [2:0] rid;
    reg insert_a,high;
    reg [147:0] quad_data;
    reg [5:0] live;
    reg [6:0] meta[0:5]; // is_alpha, group, key, row, high
    wire fetch=(age>=3 && age<=18) || (age>=22 && age<=73);
    assign rd={block_id[0],rid};
    integer j;
    always @(posedge clk) begin
        if(!rst_n) begin
            age<=0; block_id<=0; rid<=0; insert_a<=0; high<=0; live<=0;
        end else begin
            if((capture || age!=0) && age<74) age<=age+1'b1;
            live<={live[4:0],fetch};
            if(fetch) begin
                if(insert_a) insert_a<=0;
                else begin
                    high<=!high;
                    if(high) begin
                        rid<=rid+1'b1;
                        if(rid==7) begin
                            block_id<=block_id+1'b1;
                            insert_a<=!block_id[0];
                        end else if(rid==3 && block_id[0]) insert_a<=1;
                    end
                end
            end
        end
        if(fetch) quad_data<=high ? sd[295:148] : sd[147:0];
        meta[0]<={insert_a,block_id,rid,high};
        for(j=1;j<6;j=j+1) meta[j]<=meta[j-1];
    end
    wire [2:0] rr=meta[0][3:1];
    wire is_a=meta[0][6];
    wire [63:0] result;
    for(genvar l=0;l<4;l=l+1) begin:g_lane
        localparam [1:0] N=l;
        wire [2:0] row_idx=is_a ? {rr[2],N} : rr;
        wire [36:0] arg=is_a ? m0[{rr[2],N}] : quad_data[l*37+:37];
        reg [36:0] dif;
        always @(posedge clk) if(live[0]) dif<=mf[row_idx]-arg;
        opt_exp_lane #(.E(E)) u_lane(.clk(clk),.ce(1'b1),.d(dif),.z(result[l*16+:16]));
`ifndef SYNTHESIS
        always @(posedge clk) if(rst_n && live[0])
            if((^{mf[row_idx],arg})===1'bx || mf[row_idx]<arg) $fatal(1,"invalid delta");
`endif
    end
    reg [63:0] av;
    reg [127:0] pr;
    reg [18:0] ps;
    reg [4:0] output_id;
    reg offered;
    wire [16:0] p01={1'b0,result[15:0]}+{1'b0,result[31:16]};
    wire [16:0] p23={1'b0,result[47:32]}+{1'b0,result[63:48]};
    wire [17:0] p0123={1'b0,p01}+{1'b0,p23};
    always @(posedge clk) begin
        offered<=rst_n && live[5] && !meta[5][6] && meta[5][0];
        if(live[5]) begin
            if(meta[5][6]) av<=result;
            else begin
                output_id<=meta[5][5:1];
                pr<={result,pr[127:64]};
                ps<=(meta[5][0] ? ps : 19'd0)+{1'b0,p0123};
            end
        end
    end
    assign {qtag,ktag,row}=output_id;
    assign alpha=ktag ? av[16*row[1:0]+:16] : 16'd0;
    assign weights=pr;
    assign denom=ps;
    assign valid=offered;
`ifndef SYNTHESIS
    reg [1:0] score_owner[0:15],max_owner[0:7],old_owner[0:7];
    reg [15:0] so;
    reg [7:0] mo,oo;
    integer m;
    always @(posedge clk) begin
        if(!rst_n) begin so<=0; mo<=0; oo<=0; end
        else begin
            if(capture) begin
                if(age>=56 || age[3] || cr!=={age[5:4],age[2:0]}) $fatal(1,"QK pitch");
                score_owner[cr[3:0]]<=cr[4:3]; so[cr[3:0]]<=1;
            end
            if(age>0 && age<56 && capture!==!age[3]) $fatal(1,"missing QK row");
            if(mv[2]) begin
                if(!mr[2][3]) begin
                    old_owner[mr[2][2:0]]<=mr[2][4:3]; oo[mr[2][2:0]]<=1;
                end
                max_owner[mr[2][2:0]]<=mr[2][4:3]; mo[mr[2][2:0]]<=1;
            end
            if(fetch && !insert_a && (!so[rd] || score_owner[rd]!==block_id ||
                (capture && rd==cr[3:0]))) $fatal(1,"score owner");
            if(live[0]) for(m=0;m<8;m=m+1)
                if(is_a ? rr[2]==m[2] : rr==m[2:0]) begin
                    if(!mo[m] || max_owner[m]!==meta[0][5:4] ||
                        (mv[2] && mr[2][2:0]==m[2:0])) $fatal(1,"max owner");
                    if(is_a && (!oo[m] || old_owner[m]!=={meta[0][5],1'b0})) $fatal(1,"m0 owner");
                end
        end
    end
`endif
endmodule
