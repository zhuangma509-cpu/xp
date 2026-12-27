`timescale 1ns/1ps
// Fixed dense split-D engine. wr_mode belongs to the outer ordered writer.
// An offer ALWAYS reaches either the folded ROB or the retiring SRAM port.
module online #(parameter E=1, LANES=4, SLOT_BITS=4)(
 input wire clk,rst_n,start,
 input wire save, input wire [4:0] save_idx,load_idx,output wire [127:0] saved,
 input wire [10:0] qbase,kbase,vbase,
 output reg busy,done,output wire offer,output wire [7:0] en,
 output wire [5:0] commit_idx,output wire [87:0] addr,output wire [127:0] wd,input wire [127:0] rd
);
 wire run=busy && rst_n;
 reg [10:0] q,k,v;
 reg [7:0] reads;
 reg [127:0] qa[0:31];
 reg [3:0] pvalid;
 reg rsp_valid;
 reg [1:0] rsp_kind;
 reg [5:0] rsp_line;
 // Q0,K0,K1,Q1 in each half. For V visit both key groups for
 // each slice, completing all 8 rows before either PV job needs it.
 wire rV=reads[7];
 wire rQ=!rV && (reads[5]==reads[4]);
 wire [5:0] offset=rV ? {reads[3],reads[2:0],reads[5:4]} :
                          {reads[5],reads[6],reads[3:0]};
 wire read=run && reads<8'd192;
 reg pipe_valid;
 wire [5:0] target;
 assign commit_idx={target[5],target[2:0],target[4:3]};
 assign offer=run && pipe_valid;
 assign en={8{read}};
 genvar j;
 for(j=0;j<8;j=j+1) begin:port
   localparam [10:0] LANE=j;
   assign addr[11*j+:11]=rV ? v+{2'd0,offset,3'd0}+LANE :
       (rQ ? q : k)+{2'd0,offset[5],LANE[2:0],offset[4:0]};
 end
 always @(posedge clk) begin
   if(!run) begin reads<=0; rsp_valid<=0; end
   else begin
     rsp_valid<=read;
     if(read) begin
        reads<=reads+1'b1;
        rsp_kind<=rQ ? 0 : (rV ? 2 : 1);
        rsp_line<=offset;
     end
   end
   done<=0;
   if(!rst_n) busy<=0;
   else if(!busy && start) begin busy<=1; q<=qbase; k<=kbase; v<=vbase; end
   else if(offer && target==63) begin busy<=0; done<=1; end
 end

 // 8 QK jobs x 16 beats followed by 16 PV jobs x 8 beats.
 // 'beat' is a logical D index in QK. The first K0 response at
 // reads=17 starts the dense train. The shadow and window checks
 // below and in the bench verify every forwarded or stored operand.
 reg [4:0] job;
 reg [3:0] ctr;
 wire pv=job>=8;
 wire [4:0] beat={job[2],ctr};
 wire [3:0] pvid=job[3:0]-4'd8;
 wire group_id=pv ? pvid[3] : job[1];
 wire key_id=job[0];
 wire [1:0] slice_id=pv ? pvid[2:1] : {1'b0,job[2]};
 wire [127:0] skew_p;
 wire hit_q=!pv && rsp_valid && rsp_kind==0 && rsp_line=={group_id,beat};
 wire hit_k=!pv && rsp_valid && rsp_kind==1 && rsp_line=={key_id,beat};
 wire issue=run && job<24 && (pv ? pvalid[{group_id,key_id}] : reads>=17);
 wire ready,rv,accept;
 wire [127:0] lhs,rhs,rhs_odd;
 wire split=pv && group_id;
 wire [1:0] v_slice=split ? {slice_id[0],1'b0} : slice_id;
 wire qwrite=run && rsp_valid && rsp_kind==0;
 wire kvwrite=run && rsp_valid && rsp_kind!=0;
 wire [5:0] kidx=pv ? {key_id,beat[2:0],v_slice} : {key_id,beat};
 // Logical two-vector V access. Even and odd words in separate physical banks.
 reg [127:0] even_bank[0:31],odd_bank[0:31];
 always @(posedge clk) if(kvwrite) begin
   if(rsp_line[0]) odd_bank[rsp_line[5:1]]<=rd;
   else even_bank[rsp_line[5:1]]<=rd;
 end
 wire [127:0] odd_read=odd_bank[kidx[5:1]];
 assign rhs_odd=odd_read;
 wire [127:0] kvread=kidx[0] ? odd_read : even_bank[kidx[5:1]];
 wire consume_q=run && !pv;
 wire [4:0] qidx=consume_q ? beat : load_idx;
 wire [127:0] qread=qa[qidx];
 assign saved=qread;
 always @(posedge clk) if(qwrite || (rst_n && save))
   qa[qwrite ? rsp_line[4:0] : save_idx]<=qwrite ? rd : wd;
`ifndef SYNTHESIS
 always @(posedge clk) if(rst_n && save && (consume_q || qwrite))
     $fatal(1,"shared QA has not drained");
`endif
`ifndef SYNTHESIS
 // The forwarded response has priority over the output of a concurrently written slot.
 reg [127:0] q_shadow[0:63], k_shadow[0:63], v_shadow[0:63];
 reg [63:0] q_ok,k_ok,v_ok;
 always @(posedge clk) begin
   if(!run) begin q_ok<=0; k_ok<=0; v_ok<=0; end
   else begin
     if(qwrite) begin q_shadow[rsp_line]<=rd; q_ok[rsp_line]<=1; end
     if(kvwrite && rsp_kind==1) begin k_shadow[rsp_line]<=rd; k_ok[rsp_line]<=1; end
     if(kvwrite && rsp_kind==2) begin v_shadow[rsp_line]<=rd; v_ok[rsp_line]<=1; end
     if(issue && ready) begin
       if(!pv) begin
         if(!hit_q && (!q_ok[{group_id,beat}] || qread!==q_shadow[{group_id,beat}])) $fatal(1,"Q owner");
         if(!hit_k && (!k_ok[kidx] || kvread!==k_shadow[kidx])) $fatal(1,"K owner");
       end else begin
         if(!v_ok[kidx] || rhs!==v_shadow[kidx]) $fatal(1,"V owner");
         if(split && (!v_ok[kidx+1] || rhs_odd!==v_shadow[kidx+1])) $fatal(1,"V odd owner");
       end
     end
   end
 end
`endif
 for(j=0;j<8;j=j+1) begin:transpose
   localparam [2:0] R=j;
   wire [2:0] orig=split ? {slice_id[1],R[2],R[0]} : R;
   assign lhs[16*j+:16]=pv ? skew_p[(orig^beat[2:0])*16+:16] :
                               (hit_q ? rd[16*j+:16] : qread[16*j+:16]);
 end
 assign rhs=hit_k ? rd : kvread;
 wire pop=rv && accept;
 wire [295:0] result;
 wire [4:0] tag;
 wire [2:0] row;
 wave #(.TAG(5),.DEPTH(25)) array(clk,run,issue,ready,lhs,rhs,
    {pv,group_id,key_id,slice_id},rv,accept,result,tag,row,rhs_odd);
 always @(posedge clk) begin
   if(!run) begin job<=0; ctr<=0; end
   else if(issue && ready) begin
     if(ctr==(pv ? 7 : 15)) begin job<=job+1'b1; ctr<=0; end
     else ctr<=ctr+1'b1;
   end
 end

 // First-half sums fit in 36 bits (16 * 65535^2). A single
 // 8-wide unsigned addition per completed row reconstructs S
 // before any clipping or comparison, preserving 37-bit QK exactly.
 wire [4:0] qslot={tag[3:2],row};
 reg [287:0] partial[0:31];
 wire [287:0] packed_half;
 reg [295:0] scores;
 reg cap;
 reg [4:0] smtag;
 for(j=0;j<8;j=j+1) begin : glue
   assign packed_half[j*36+:36]=result[j*37+:36];
   always @(posedge clk)
     scores[j*37+:37]<={1'b0,partial[qslot][36*j+:36]}+{1'b0,result[37*j+:36]};
 end
 always @(posedge clk) begin
   if(pop && !tag[4] && !tag[0]) partial[qslot]<=packed_half;
   cap<=run && pop && !tag[4] && tag[0];
   smtag<=qslot;
 end
`ifndef SYNTHESIS
 reg [31:0] halves;
 integer lane;
 always @(posedge clk) begin
   if(!run) halves<=0;
   else if(pop && !tag[4]) begin
     if(halves[qslot]!==tag[0]) $fatal(1,"QK partial order");
     halves[qslot]<=!tag[0];
     for(lane=0;lane<8;lane=lane+1)
       if((^result[37*lane+:37])===1'bx || result[37*lane+:37]>37'd68717379600)
         $fatal(1,"QK partial overflow");
   end
 end
`endif
 // Each score row is consumed twice. Key groups use disjoint slots.
 reg [295:0] score[0:15];
 always @(posedge clk) if(run && cap) score[smtag[3:0]]<=scores;
 wire sv,sq,sk;
 wire [2:0] sr;
 wire [3:0] sidx;
 wire [15:0] a_code;
 // Nearest conversion from gain 65535 to Q16, including 65535 -> 65536.
 wire [16:0] a={1'b0,a_code}+{16'd0,a_code[15]};
 wire [18:0] sum;
 wire [127:0] p;
 for(j=0;j<8;j=j+1) begin : pbank
   localparam [2:0] bank=j;
   reg [15:0] tile[0:31];
   wire [2:0] readrow=bank^beat[2:0];
   wire [2:0] writecol=bank^sr;
   always @(posedge clk) if(run && sv)
     tile[{sq,sk,sr}]<=p[writecol*16+:16];
   assign skew_p[16*j+:16]=tile[{group_id,key_id,readrow}];
 end
`ifndef SYNTHESIS
 reg [127:0] p_ref[0:31];
 reg [31:0] pwritten;
 integer ii;
 always @(posedge clk) begin
   if(!run) pwritten<=0;
   else begin
     if(sv) begin p_ref[{sq,sk,sr}]<=p; pwritten[{sq,sk,sr}]<=1; end
     if(issue && ready && pv)
       for(ii=0;ii<8;ii=ii+1)
         if(!pwritten[{group_id,key_id,ii[2:0]}] ||
            skew_p[(beat[2:0]^ii[2:0])*16+:16]!==p_ref[{group_id,key_id,ii[2:0]}][beat[2:0]*16+:16])
            $fatal(1,"P bank owner");
   end
 end
`endif
 opt_sm #(.E(E)) sm(.clk(clk),.rst_n(run),.capture(cap),.cr(smtag),.scores(scores),
   .rd(sidx),.sd(score[sidx]),.valid(sv),.row(sr),.qtag(sq),.ktag(sk),
   .alpha(a_code),.denom(sum),.weights(p));
 reg [18:0] d0[0:15];
 reg [16:0] alpha[0:15];
 reg [20:0] denom[0:15];
 wire [34:0] ds=d0[{sq,sr}]*a;
`ifndef SYNTHESIS
 wire [20:0] dval={2'd0,sum}+{2'd0,ds[34:16]}+(ds[15] && (ds[16] || |ds[14:0]));
`endif
 reg d_pending;
 reg [3:0] dtag;
 reg [34:0] dprod;
 reg [18:0] dnew;
 wire [20:0] dcommit={2'd0,dnew}+{2'd0,dprod[34:16]}+(dprod[15] && (dprod[16] || |dprod[14:0]));
 always @(posedge clk) begin
   d_pending<=run && sv && sk;
   dtag<={sq,sr};
   dprod<=ds;
   dnew<=sum;
   if(run && d_pending) denom[dtag]<=dcommit;
 end
 always @(posedge clk) begin
   if(!run) pvalid<=0;
   else if(sv) begin
     if(sr==7) pvalid[{sq,sk}]<=1;
     if(sk) alpha[{sq,sr}]<=a;
     else d0[{sq,sr}]<=sum;
   end
 end

 // Paired PV words use a 16-entry bank per key group.
 localparam DEPTH=1<<SLOT_BITS;
 // QK still uses the full 37 bits. A PV block sum is at most
 // 8*65535*65535 = 34358689800. DROP controls the divider shift.
 // Storage drops DROP+1 bits because the numerator's scale doubled.
 localparam integer DROP=10;
 localparam integer BW=34-DROP;
 wire [8*BW-1:0] compact;
 for(j=0;j<8;j=j+1) begin:storage_lane
   pv_quant #(.DROP(DROP)) quantize(.raw(result[37*j+:35]),.b(compact[BW*j+:BW]));
`ifndef SYNTHESIS
   always @(posedge clk) if(run && pop && tag[4]) begin
     if(result[37*j+35+:2]!==2'b00 || (^result[37*j+:35])===1'bx ||
        result[37*j+:35]>35'd34358689800)
       $fatal(1,"PV block out of range, lane=%0d",j);
   end
`endif
 end
 reg [8*BW-1:0] first[0:DEPTH-1],second[0:DEPTH-1];
 reg [DEPTH-1:0] fvalid,svalid;
 wire [3:0] out_row={tag[3],row};
 wire [SLOT_BITS-1:0] put={tag[0],row};
 reg [5:0] owner0[0:DEPTH-1],owner1[0:DEPTH-1];
 assign accept=!tag[4] || !(tag[2]?svalid[put]:fvalid[put]);
 wire [5:0] pv_owner=tag[3] ? {tag[3],tag[0],row[1],tag[1],row[2],row[0]} : {out_row[3],tag[1:0],out_row[2:0]};
 reg [6:0] head;
 // Keep the physical slot indexed by job parity and physical row.
 // The logical h selects the correct alpha, denominator, and final address.
 function automatic [2:0] paired_row(input [2:0] raw);
   case(raw)
     3'd0: paired_row=3'd0;
     3'd1: paired_row=3'd2;
     3'd2: paired_row=3'd1;
     3'd3: paired_row=3'd3;
     3'd4: paired_row=3'd4;
     3'd5: paired_row=3'd6;
     3'd6: paired_row=3'd5;
     3'd7: paired_row=3'd7;
     default: paired_row=0;
   endcase
 endfunction
 wire [2:0] read_row=head[5] ? paired_row(head[2:0]) : head[2:0];
 wire [SLOT_BITS-1:0] slot={head[3],read_row};
 wire [5:0] h=head[5] ? {head[5],head[3],read_row[1],head[4],read_row[2],read_row[0]} : head[5:0];
 wire [3:0] r={h[5],h[2:0]};
 localparam LAST=8/LANES-1;
 reg [2:0] part;
 wire ce=1'b1;
 reg [9:0] live;
 wire available=run && head<64;
 // Bypass only the second operand on the first half of the matching
 // pair. The same word is committed to bank 1 for its high half.
 wire pv_match=pop && tag[4] && tag[2] && part==0 &&
               !svalid[slot] && fvalid[slot] && owner0[slot]==h &&
               pv_owner==h;
 wire take=available && pvalid[{h[5],1'b1}] &&
      fvalid[slot] && owner0[slot]==h && (pv_match || (svalid[slot] && owner1[slot]==h));
 always @(posedge clk) begin
   if(!run) begin fvalid<=0; svalid<=0; head<=0; part<=0; end
   else begin
     if(pop && tag[4]) begin
       if(tag[2]) begin second[put]<=compact; owner1[put]<=pv_owner; svalid[put]<=1; end
       else begin first[put]<=compact; owner0[put]<=pv_owner; fvalid[put]<=1; end
     end
     if(take) begin
       if(part==LAST) begin part<=0; head<=head+1; fvalid[slot]<=0; svalid[slot]<=0; end
       else part<=part+1;
     end
   end
 end

 // Two merge stages followed by 8 stages of exact division, all with the same CE.
 reg [8:0] ids[0:9];
 reg [127:0] packdata;
 reg [5:0] dst;
`ifndef SYNTHESIS
 reg [5:0] low_dst;
 reg low_valid;
`endif
 reg [20:0] d1,d2;
 wire [35*LANES-1:0] merged;
 wire [16*LANES-1:0] norm;
 // No write backpressure at the fixed course interface.
 assign wd=packdata;
 assign target=dst;
`ifndef SYNTHESIS
 always @(posedge clk) if(run && pipe_valid) begin
   if(offer!==1'b1 ||
      (reads<192 && (!save || !read || !rsp_valid || rsp_kind!=2)))
     $fatal(1,"static CE violated, reads=%d response=%b offer=%b",reads,rsp_valid,offer);
 end
`endif
 for(j=0;j<LANES;j=j+1) begin:math
   wire [2:0] col=part*4+j;
   wire [BW-1:0] u0=first[slot][BW*col+:BW];
   wire [BW-1:0] residual=pv_match ? compact[BW*j+:BW] : second[slot][BW*col+:BW];
   wire [BW:0] c;
   pv_merge #(.DROP(DROP)) history(.clk(clk),.ce(ce),.b0(u0),.b1(residual),
                                  .alpha(alpha[r]),.c(c));
   // satdiv forms 2*U. Use U=C<<10 for a full numerator C<<11.
   wire [34:0] u={c,{DROP{1'b0}}};
   satdiv unit(.clk(clk),.ce(ce),.u(u),.d(d2),.y(norm[16*j+:16]));
   assign merged[35*j+:35]=u;
 end
 integer kpipe;
 always @(posedge clk) begin
   if(!run) begin
     pipe_valid<=0; live<=0;
`ifndef SYNTHESIS
     low_valid<=0;
`endif
   end
   else if(ce) begin
     live<={live[8:0],take};
     ids[0]<={h,part};
     for(kpipe=1;kpipe<=9;kpipe=kpipe+1) ids[kpipe]<=ids[kpipe-1];
     d1<=denom[r]; d2<=d1;
     pipe_valid<=live[9] && ids[9][2:0]==LAST;
     if(live[9]) begin
       dst<=ids[9][8:3];
       packdata[ids[9][0]*64+:64]<=norm;
     end
`ifndef SYNTHESIS
     if(LANES!=4 || d2>21'd1048576 && live[1]) $fatal(1,"unsupported packing mode");
     if(live[9] && ids[9][0] && (low_valid!==1'b1 || ids[9][8:3]!==low_dst))
       $fatal(1,"packet halves");
     low_valid<=live[9] && !ids[9][0];
     low_dst<=ids[9][8:3];
`endif
   end
 end
endmodule

// Storage RNE after 11 bits, satdiv forms the last factor of 2.
// The proven input bound leaves at least 2^18 raw counts of headroom.
module pv_quant #(parameter integer DROP=10)(
 input wire [34:0] raw, output wire [33-DROP:0] b
);
 wire round_up=raw[DROP] && (raw[DROP+1] || (|raw[DROP-1:0]));
 assign b=raw[34:DROP+1]+round_up;
endmodule

// Two CE advances from partial reads to merged compact numerator.
module pv_merge #(parameter integer DROP=10)(
 input wire clk, ce, input wire [33-DROP:0] b0, b1,
 input wire [16:0] alpha, output reg [34-DROP:0] c
);
 localparam integer BW=34-DROP;
 reg [BW+16:0] scaled;
 reg [BW-1:0] addend;
 wire round_up=scaled[15] && (scaled[16] || (|scaled[14:0]));
 always @(posedge clk) if(ce) begin
   scaled<=b0*alpha;
   addend<=b1;
   c<={1'b0,addend}+scaled[BW+16:16]+round_up;
 end
endmodule
