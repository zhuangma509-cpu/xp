`timescale 1ns/1ps
// Simulation branch with variable spacing between full 8-row bursts.
// Header, max tree and history update adapted from frozen rtl/opt_sm.v.
module opt_sm #(
    parameter E = 0
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         capture,
    input  wire [2:0]   cr,
    input  wire [295:0] scores,
    input  wire         start,
    input  wire         kv,
    input  wire         qb,
    output wire         ready,
    output wire [2:0]   rd,
    input  wire [295:0] sd,
    output wire         valid,
    input  wire         accept,
    output wire [2:0]   row,
    output wire         qtag,
    output wire         ktag,
    output wire [36:0]  old,
    output wire [36:0]  fin,
    output wire [15:0]  alpha,
    output wire         bypass,
    output wire [18:0]  denom,
    output wire [127:0] weights
);
    function [36:0] mx(input [36:0] a, input [36:0] b);
    begin
        mx = (a > b) ? a : b;
    end
    endfunction

    // Max reduction tree + history maxima.
    reg [36:0] pairs [0:3];
    reg [36:0] halves [0:1];
    reg [36:0] localmax;
    reg [36:0] m0 [0:7];
    reg [36:0] mf [0:7];
    reg [2:0]  mr [0:2];
    reg [2:0]  mv;
    integer i;
    always @(posedge clk) begin
        if (!rst_n) begin
            mv <= 3'd0;
            mr[0] <= 3'd0; mr[1] <= 3'd0; mr[2] <= 3'd0;
            localmax <= 37'd0;
            for (i = 0; i < 4; i = i + 1) pairs[i] <= 37'd0;
            halves[0] <= 37'd0; halves[1] <= 37'd0;
            for (i = 0; i < 8; i = i + 1) begin
                m0[i] <= 37'd0;
                mf[i] <= 37'd0;
            end
        end else begin
            mv <= {mv[1:0], capture};
            if (capture) begin
                mr[0] <= cr;
                for (i = 0; i < 4; i = i + 1)
                    pairs[i] <= mx(scores[74*i +: 37], scores[74*i+37 +: 37]);
            end
            if (mv[0]) begin
                mr[1] <= mr[0];
                halves[0] <= mx(pairs[0], pairs[1]);
                halves[1] <= mx(pairs[2], pairs[3]);
            end
            if (mv[1]) begin
                mr[2] <= mr[1];
                localmax <= mx(halves[0], halves[1]);
            end
            if (mv[2]) begin
                if (!kv)
                    m0[mr[2]] <= localmax;
                mf[mr[2]] <= kv ? mx(m0[mr[2]], localmax) : localmax;
            end
        end
    end

    // One start per FRAME. QK pitch >=32 edges. The core ties accept high.
    // Start prefetch when the first maximum is about to commit.
    reg busy,insert_a;
    reg [1:0] block_id,pair_id;
    reg [2:0] rid;
    reg [73:0] pair_data;
    reg [5:0] live;
    reg [7:0] meta [0:5];  // is_alpha, group, key block, row, pair number
    reg [73:0] dif;
    wire [31:0] result;
    assign ready = mv[2] && mr[2]==0 && !qb && !kv && !busy;
    wire go = start && ready;
    // Ticket on completion of the first maximum in the next burst.
    // For consecutive QK bursts avoid an extra bubble on the arrival cycle.
    reg [2:0] mature;
    wire incoming = mv[2] && mr[2]==0;
    always @(posedge clk) begin
        if (!rst_n) mature<=0;
        else if (incoming) mature<=mature+1'b1;
    end
    wire fetch = (busy || go) && (incoming || mature>{1'b0,block_id});
    assign rd = rid;

    integer j;
    always @(posedge clk) begin
        if (!rst_n) begin
            busy<=0; insert_a<=0; block_id<=0; pair_id<=0; rid<=0;
            live<=0;
        end else begin
            live <= {live[4:0],fetch};
            if (fetch) begin
                busy<=1;
                if (insert_a) begin
                    insert_a<=0;
                end else begin
                    // After pair 0 of every even row in the second block,
                    // insert one α transaction for this row and the next.
                    insert_a<=block_id[0] && !rid[0] && pair_id==0;
                    pair_id<=pair_id+1'b1;
                    if (pair_id==3) begin
                        rid<=rid+1'b1;
                        if (rid==7) begin
                            block_id<=block_id+1'b1;
                            if (block_id==3) busy<=0;
                        end
                    end
                end
            end
        end
        if (fetch) pair_data<=sd[pair_id*74+:74];
        meta[0]<={insert_a,block_id,rid,pair_id};
        for (j=1;j<6;j=j+1) meta[j]<=meta[j-1];
    end

    wire [2:0] rr = meta[0][4:2];
    wire [2:0] odd_r = {rr[2:1],1'b1};
    wire is_a = meta[0][7];
    always @(posedge clk) if (live[0]) begin
        dif[36:0] <= mf[rr] - (is_a ? m0[rr] : pair_data[36:0]);
        dif[73:37] <= (is_a ? mf[odd_r] : mf[rr]) - (is_a ? m0[odd_r] : pair_data[73:37]);
    end
    for (genvar l=0;l<2;l=l+1) begin : g_lane
        opt_exp_lane #(.E(E)) u_lane (.clk(clk),.ce(1'b1),.d(dif[l*37+:37]),.z(result[l*16+:16]));
    end

    // Old and new maximums are diagnostic only in direct4. Send snapshots
    // rather than expose values from a later block after score slot reuse.
    reg [73:0] history[0:5];
    integer k;
    always @(posedge clk) begin
        history[0]<={m0[rr],mf[rr]};
        for (k=1;k<6;k=k+1) history[k]<=history[k-1];
    end
    assign {old,fin}=history[5];
    assign bypass=ktag && old==fin;

    reg [31:0] av;
    reg [127:0] pr;
    reg [18:0] ps;
    reg [4:0] output_id;
    reg offered;
    wire [16:0] pair_sum = {1'b0,result[15:0]}+{1'b0,result[31:16]};
    always @(posedge clk) begin
        if (!rst_n) offered<=0;
        else offered<=live[5] && !meta[5][7] && meta[5][1:0]==3;
        if (live[5]) begin
            if (meta[5][7]) av<=result;
            else begin
                output_id<=meta[5][6:2];
                pr<={result,pr[127:32]};
                ps<=(meta[5][1:0]==0 ? 19'd0 : ps)+pair_sum;
            end
        end
    end
    assign {qtag,ktag,row}=output_id;
    assign alpha=ktag ? (row[0] ? av[31:16] : av[15:0]) : 16'd0;
    assign weights=pr;
    assign denom=ps;
    assign valid=offered;

`ifndef SYNTHESIS
    // Eight consecutive rows per burst, ordered blocks, first-to-first >=32.
    integer age,next_row;
    always @(posedge clk) begin
        if (!rst_n) begin age<=32; next_row<=0; end
        else begin
            age<=age+1;
            if (capture) begin
                if (cr!=next_row || (cr==0 && age<32)) $fatal(1,"invalid burst");
                if (cr==0) age<=1;
                next_row<=(next_row+1)%8;
            end else if (next_row!=0) $fatal(1,"gap within QK burst");
            if (mature>4) $fatal(1,"excess bursts");
            if (!accept || start!==ready) $fatal(1,"fixed SM contract");
            if (fetch && !insert_a && capture && cr==rid) $fatal(1,"same-edge score reuse");
        end
    end
`endif
endmodule
