`timescale 1ns/1ps
// Experimental online engine. Config inputs held constant through a frame.
// Base ports use word addresses. allow is an internal arbitration grant,
// tied high for the public SRAM interface. No off-chip ready implied.
module online #(parameter E=0, LANES=4, SLOT_BITS=6)(
 input wire clk,rst_n,start,allow,front,pairing,early,
 input wire save, input wire [4:0] save_idx,load_idx,output wire [127:0] saved,
 input wire [4:0] gap,
 input wire [1:0] shortcut,vpolicy,packing, input wire prune,
 input wire [10:0] qbase,kbase,vbase,obase,
 output reg busy,done,output wire wr,output wire [7:0] en,
 output wire [5:0] commit_idx,output wire [87:0] addr,output wire [127:0] wd,input wire [127:0] rd
);
 wire run=busy && rst_n;
 reg [10:0] q,k,v,o;
 reg [7:0] reads;
 // 32 Q slots overwritten by the second Q group. 64 K slots become V.
 reg [127:0] qa[0:31];
 // Dense supply is identical through the first 128 beats. Later use actual SM results.
 reg [3:0] pvalid;
 reg [15:0] loaded;
 reg rsp_valid;
 reg [7:0] returned;
 reg [1:0] rsp_kind;
 reg [5:0] rsp_line;
 reg [15:0] active0,active1;
 reg [15:0] wanted[0:1];
 reg [15:0] confident;
 reg [3:0] winner[0:15];
 wire [1:0] skip={&confident[15:8],&confident[7:0]} & {2{shortcut>=2}};
 wire [1:0] classified={pvalid[3],pvalid[1]};
 wire [15:0] demand=(classified[0]?wanted[0]:0)|(classified[1]?wanted[1]:0);
 // Fixed dense mode only. Count successful requests and keep response draining.
 wire more_reads=reads<8'd192;
 wire [2:0] block_id=reads[7:5];
 // Fixed-read policy only. Visit rows 8..15 per slice, after 32 ordinary V0 reads.
 wire [5:0] offset=reads>=8'd160 ? {1'b1,reads[2:0],reads[4:3]}:reads[7]?reads[5:0]:{block_id==2 || block_id==3,reads[4:0]};
 wire rQ=block_id==0 || block_id==3;
 wire rV=block_id>=4;

 reg pipe_valid;
 wire valid_out=pipe_valid;
 wire [5:0] target;
 assign commit_idx={target[5],target[2:0],target[4:3]};
 wire drain_v=valid_out && target==63 && (more_reads || rsp_valid);
 wire read=run && (!valid_out || drain_v) && allow && more_reads;
 assign wr=run && valid_out && allow && !drain_v;
 assign en={8{read||wr}};
 genvar j;
 for(j=0;j<8;j=j+1) begin:port
   assign addr[11*j+:11]=wr ? o+{target[5],target[2:0],target[4:3],3'b000}+j :
       rV ? v+{offset,3'b000}+j :
       (rQ?q:k)+{offset[5],8'd0}+offset[4:0]+32*j;
 end
 // Capture the response even if no request can be issued in this cycle.
 always @(posedge clk) begin
   if(!run) begin reads<=0; returned<=0; rsp_valid<=0; loaded<=0; end
   else begin
     rsp_valid<=read;
     if(read) begin
        reads<=reads+1;
        rsp_kind<=rQ?0:(rV?2:1);
        rsp_line<=offset;
     end
     if(rsp_valid) begin
        returned<=returned+1;
        case(rsp_kind)
           0: ;
           1: ;
           2: begin
               
               if(rsp_line[1:0]==3) loaded[rsp_line[5:2]]<=1;
           end
           default: ;
        endcase
     end
   end
 end
 always @(posedge clk) begin
   done<=0;
   if(!rst_n) busy<=0;
   else if(!busy && start) begin busy<=1; q<=qbase; k<=kbase; v<=vbase; o<=obase; end
   else if(wr && target==63) begin busy<=0; done<=1; end
 end

 // front=0 completes QK,QK,8 PV for one group before the other.
 reg [4:0] job,beat,bubble;
 wire [4:0] localjob=job>=10?job-5'd10:job;
 wire pv=front?job>=4:localjob>=2;
 wire [4:0] pvid=front?job-5'd4:localjob-5'd2;
 wire group_id=front?(pv?pvid[3]:job[1]):job>=10;
 wire key_id=pv?(pairing?pvid[0]:pvid[2]):job[0];
 wire [1:0] slice_id=pv?(pairing?pvid[2:1]:pvid[1:0]):0;
 wire [127:0] skew_p;
 // Packing is causal. A scan can start only after all denominators are available.
 reg [5:0] scan;
 reg [4:0] count0,count1;
 reg [3:0] route0[0:15],route1[0:15];
 reg [15:0] route_valid0,route_valid1;
 wire [3:0] candidate=scan[3:0];
 wire [1:0] shape={active1[candidate],active0[candidate]};
 wire [1:0] phase_mask=scan<16?1:(scan<32?3:2);
 wire scan_ready=(packing==0) || (scan==(packing==1?48:16));
 wire scanning=run && &classified && !scan_ready;
 wire admit0=packing==1 ? shape==phase_mask : shape[0];
 wire admit1=packing==1 ? shape==phase_mask : shape[1];
 always @(posedge clk) begin
   if(!run) begin scan<=0; count0<=0; count1<=0; route_valid0<=0; route_valid1<=0; end
   else if(scanning) begin
     scan<=scan+1;
     if(!skip[candidate[3]]) begin
       if(admit0) begin
         route0[count0[3:0]]<=candidate; route_valid0[count0[3:0]]<=shape[0]; count0<=count0+1;
       end
       if(admit1) begin
         route1[count1[3:0]]<=candidate; route_valid1[count1[3:0]]<=shape[1]; count1<=count1+1;
       end
     end
   end
 end
 wire [15:0] av=key_id?active1:active0;
 wire [15:0] slots=packing==0?av:(key_id?route_valid1:route_valid0);
 wire has_work=group_id? |slots[15:8] : |slots[7:0];
 wire can_choose=packing!=0?scan_ready:classified[group_id];
 wire omit=packing!=0?!has_work:(skip[group_id] || (prune && !has_work));
 wire cancel=run && job<20 && pv && can_choose && omit;
 wire [15:0] job_v=packing!=0?demand:wanted[group_id];
 wire [7:0] job_rows=key_id?job_v[15:8]:job_v[7:0];
 wire [7:0] have_rows=key_id?loaded[15:8]:loaded[7:0];
 // Each V1 slice has returned after counts 168,176,184,192 respectively.
 wire vready=key_id ? (returned>=8'd168+{slice_id,3'b000}) : (returned>=8'd160);
 wire hit_q=!pv && rsp_valid && rsp_kind==0 && rsp_line=={group_id,beat};
 wire hit_k=!pv && rsp_valid && rsp_kind==1 && rsp_line=={key_id,beat};
 // Require the entire earlier prefix in storage, even when this response matches.
 wire [7:0] qk_need=group_id?(key_id?8'd128:8'd97+beat):
                              (key_id?8'd65+beat:8'd33+beat);
 wire forwardable=(hit_q||hit_k) && returned+8'd1==qk_need;
 wire ready_for_job=pv?(can_choose && !omit && vready):
                       (returned>=qk_need || forwardable);
 wire issue=run && job<20 && bubble==0 && ready_for_job;
 // All V words have returned before group 1. Read two eight-word
 // vectors for each of these 64 beats. QK and group 0 are unchanged.
 wire [127:0] lhs,rhs,rhs_odd;
 wire split=pv && group_id;
 wire [1:0] v_slice=split ? {slice_id[0],1'b0} : slice_id;
 assign rhs_odd=odd_read;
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
   wire [3:0] token=split ? {group_id,slice_id[1],R[2],R[0]} : {group_id,R};
   wire [3:0] orig=packing==0?token:(key_id?route1[token]:route0[token]);
   wire enabled=packing==0 || slots[token];
   assign lhs[16*j+:16]=pv?(enabled?skew_p[(orig[2:0]^beat[2:0])*16+:16]:16'd0):
                               (hit_q ? rd[16*j+:16] : qread[16*j+:16]);
 end
 assign rhs=pv ? kvread : (hit_k ? rd : kvread);
 wire ready,rv,accept;
 wire pop=rv && accept;
 wire [295:0] result;
 wire [4:0] tag;
 wire [2:0] row;
 wave #(.TAG(5),.DEPTH(25)) array(clk,run,issue,ready,lhs,rhs,
    {pv,group_id,key_id,slice_id},rv,accept,result,tag,row,rhs_odd);
 always @(posedge clk) begin
   if(!run) begin job<=0; beat<=0; bubble<=0; end
   else if(cancel) begin job<=job+1; beat<=0; end
   else if(bubble!=0) bubble<=bubble-1;
   else if(issue && ready) begin
     if(beat==(pv?7:31)) begin job<=job+1; beat<=0; bubble<=gap; end
     else beat<=beat+1;
   end
 end

 reg [295:0] score[0:7];
 reg [1:0] smtag;
 wire cap=pop && !tag[4];
 wire smgo,sv,sq,sk;
 wire [2:0] sr,sidx;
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
 wire [36:0] m0,mf;
 opt_sm #(.E(E)) sm(.clk(clk),.rst_n(run),.capture(cap),.cr(row),.scores(result),
   .start(smgo),.ready(smgo),.qb(smtag[1]),.kv(smtag[0]),.rd(sidx),.sd(score[sidx]),
   .valid(sv),.accept(1'b1),.row(sr),.qtag(sq),.ktag(sk),
   .old(m0),.fin(mf),.alpha(a_code),.denom(sum),.weights(p));
 // Running top-two across both 8-key blocks; ties are retained as equal runner-up.
 reg [36:0] best0[0:7],runner0[0:7];
 reg [2:0] key0[0:7];
 reg [36:0] best,runner;
 reg [3:0] best_key;
 integer t;
 always @* begin
   best=tag[2]?best0[row]:0;
   runner=tag[2]?runner0[row]:0;
   best_key=tag[2]?{1'b0,key0[row]}:0;
   for(t=0;t<8;t=t+1) begin
      if(result[t*37+:37]>best) begin
         runner=best; best=result[t*37+:37]; best_key={tag[2],t[2:0]};
      end else if(result[t*37+:37]>runner) runner=result[t*37+:37];
   end
 end
 wire [3:0] score_row={tag[3],row};
 wire [3:0] sm_row={sq,sr};
 wire [7:0] need0,need1;
 for(j=0;j<8;j=j+1) begin:cols
   assign need0[j]=1'b0; // no pruning, no packing, all V fetched
   assign need1[j]=p[j*16+:16]!=0;
 end
 always @(posedge clk) begin
    if(!run) begin
       wanted[0]<=0; wanted[1]<=0; active0<=0; active1<=0; confident<=0;
    end else begin
       if(cap && shortcut!=0) begin
          if(!tag[2]) begin best0[row]<=best; runner0[row]<=runner; key0[row]<=best_key[2:0]; end
          else begin
             confident[score_row]<=best-runner>=37'd949717;
             winner[score_row]<=best_key;
          end
       end
       if(sv && sk) begin
          active0[sm_row]<=|need0; active1[sm_row]<=|need1;
          wanted[sq]<=wanted[sq]|{need1,need0};
       end
    end
 end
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
 wire invready,invfinish,ig;
 wire [167:0] invdata;
 reg [1:0] issued,second_seen;
 wire want=0, invstart=0;
 assign invfinish=0;
 assign ig=0;
 assign invdata=0;
 always @(posedge clk) begin
   if(!run) begin pvalid<=0; issued<=0; second_seen<=0; end
   else begin
     if(cap) begin smtag<=tag[3:2]; score[row]<=result; end
     if(sv) begin

       if(sr==7) pvalid[{sq,sk}]<=1;
       if(sk) alpha[{sq,sr}]<=a;
       else d0[{sq,sr}]<=sum;
     end
     if(pop && tag[4] && tag[2]) second_seen[tag[3]]<=1;
     if(invstart) issued[want]<=1;
   end
 end

 // Two banks indexed by group, channel tile and row. Each bank sees at most
 // one write and one read per cycle. Counters below avoid overwriting rows.
 // Fewer than 32 slots require paired PV. Both halves advance in
 // identical order. Backpressure stops the wave FIFO before slot reuse.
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
   always @(posedge clk) if(run && pop && tag[4] && keep) begin
     if(result[37*j+35+:2]!==2'b00 || (^result[37*j+:35])===1'bx ||
        result[37*j+:35]>35'd34358689800)
       $fatal(1,"PV block out of range, lane=%0d",j);
   end
`endif
 end
 reg [8*BW-1:0] first[0:DEPTH-1],second[0:DEPTH-1];
 reg [DEPTH-1:0] fvalid,svalid;
 // Packing permits arbitrary row order and uses 64 slots. Fixed mode uses 16.
 wire [3:0] out_token={tag[3],row};
 wire [3:0] out_row=packing==0?out_token:(tag[2]?route1[out_token]:route0[out_token]);
 wire keep=packing==0 || (tag[2]?route_valid1[out_token]:route_valid0[out_token]);
 wire [SLOT_BITS-1:0] put={out_row[3],tag[1:0],out_row[2:0]} & (packing!=0?63:15);
 reg [5:0] owner0[0:DEPTH-1],owner1[0:DEPTH-1];
 assign accept=!tag[4] || !keep || !(tag[2]?svalid[put]:fvalid[put]);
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
 reg [7:0] live;
 wire bypass=skip[h[5]];
 wire missing0=bypass || (packing!=0?!active0[r]:(prune && !(h[5]? |active0[15:8] : |active0[7:0])));
 wire missing1=bypass || (packing!=0?!active1[r]:(prune && !(h[5]? |active1[15:8] : |active1[7:0])));
 wire available=run && scan_ready && head<64 && classified[h[5]] && ce;
 wire read_copy=bypass && loaded[winner[r]];
 wire copy_go=available && read_copy && shortcut==3 && live==0;
 // Bypass only the second operand on the first half of the matching
 // pair. The same word is committed to bank 1 for its high half.
 wire pv_match=pop && tag[4] && tag[2] && keep && part==0 &&
               !svalid[slot] && fvalid[slot] && owner0[slot]==h &&
               pv_owner==h;
 wire take=available && pvalid[{h[5],1'b1}] &&
    (bypass ? (shortcut==2 && read_copy) :
     ((missing0 || (fvalid[slot] && owner0[slot]==h)) && (missing1 || pv_match || (svalid[slot] && owner1[slot]==h))));
 wire [127:0] copy_data=128'd0; // shortcut=0
 always @(posedge clk) begin
   if(!run) begin fvalid<=0; svalid<=0; head<=0; part<=0; end
   else begin
     if(pop && tag[4] && keep) begin
       if(tag[2]) begin second[put]<=compact; owner1[put]<=pv_owner; svalid[put]<=1; end
       else begin first[put]<=compact; owner0[put]<=pv_owner; fvalid[put]<=1; end
     end
     if(copy_go) begin head<=head+1; part<=0; end
     else if(take) begin
       if(part==LAST) begin part<=0; head<=head+1; if(!missing0) fvalid[slot]<=0; if(!missing1) svalid[slot]<=0; end
       else part<=part+1;
     end
   end
 end

 // Two merge stages followed by 6 stages of exact division, all with the same CE.
 reg [8:0] ids[0:7];
 reg [5:0] dst;
 reg [127:0] packdata;
 reg [20:0] d1,d2,d3,d4,rc1,rc2;
 wire [35*LANES-1:0] merged;
 wire [16*LANES-1:0] norm;
 // No write backpressure at the fixed course interface.
 assign wd=packdata;
 assign target=dst;
`ifndef SYNTHESIS
 always @(posedge clk) if(run && pipe_valid) begin
   if({allow,reads,rsp_valid,wr}!=={1'b1,8'd192,1'b0,1'b1})
     $fatal(1,"static CE violated, allow=%b reads=%d response=%b wr=%b",allow,reads,rsp_valid,wr);
 end
`endif
 wire [99:0] lane_c;
 wire [139:0] fixed_u;
 wire [20:0] fixed_d;
 equal_fix unify(.c(lane_c),.d(d2),.u(fixed_u),.den(fixed_d));
 for(j=0;j<LANES;j=j+1) begin:math
   wire [2:0] col=part*4+j;
   wire [BW-1:0] u0=missing0 ? {BW{1'b0}} : first[slot][BW*col+:BW];
   wire [BW-1:0] u1=missing1 ? {BW{1'b0}} : (pv_match ? compact[BW*j+:BW] : second[slot][BW*col+:BW]);
   wire [BW-1:0] residual=bypass ?
              {3'b0,copy_data[16*col+:16],{(15-DROP){1'b0}}} : u1;
   wire [BW:0] c;
   pv_merge #(.DROP(DROP)) history(.clk(clk),.ce(ce),.b0(u0),.b1(residual),
                                  .alpha(alpha[r]),.c(c));
   // satdiv forms 2*U. Use U=C<<10 for a full numerator C<<11.
   assign lane_c[j*25+:25]=c;
   wire [34:0] u=fixed_u[j*35+:35];
   satdiv unit(.clk(clk),.ce(ce),.u(u),.d(fixed_d),.y(norm[16*j+:16]));
   assign merged[35*j+:35]=u;
 end
 integer kpipe;
 always @(posedge clk) begin
   if(!run) begin pipe_valid<=0; live<=0; end
   else if(ce) begin
     live<={live[6:0],take};
     ids[0]<={h,part};
     for(kpipe=1;kpipe<=7;kpipe=kpipe+1) ids[kpipe]<=ids[kpipe-1];
     d1<=denom[r]; d2<=d1;
     pipe_valid<=copy_go || (live[7] && ids[7][2:0]==LAST);
     if(copy_go) begin dst<=h; packdata<=copy_data; end
     else if(live[7]) begin
       dst<=ids[7][8:3];
       packdata[ids[7][2:0]*LANES*16+:LANES*16]<=norm;
     end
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
