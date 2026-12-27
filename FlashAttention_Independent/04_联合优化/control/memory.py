"""Static course-mode storage specializations, plus an exact non-restoring option."""
from pathlib import Path
import shutil,re
from ooc import B,SOURCES,P
def one(s,old,new):
    if s.count(old)!=1:raise ValueError(old)
    return s.replace(old,new)
def fold(s,t,shared):
    t=one(t,'reg [127:0] result [0:63];','wire [127:0] saved;' if shared else 'reg [127:0] result [0:31];')
    t=one(t,'if (rst_n && store) result[incoming]<=wd;', '''`ifndef SYNTHESIS
        if (rst_n && store && valid[incoming^6'd32]!==1'b0) $fatal(1,"folded ROB collision");
        if (rst_n && store && retire && incoming[4:0]==head[4:0]) $fatal(1,"same slot ROB");
`endif''' + ('' if shared else '\n        if (rst_n && store) result[incoming[4:0]]<=wd;'))
    t=one(t,'wd : result[head];','wd : saved;' if shared else 'wd : result[head[4:0]];')
    if shared:
        t=one(t,'.addr(addr),.wd(wd),','.save(store),.save_idx(incoming[4:0]),.load_idx(head[4:0]),.saved(saved),\n        .addr(addr),.wd(wd),')
        s=one(s,' input wire clk,rst_n,start,allow,front,pairing,early,',''' input wire clk,rst_n,start,allow,front,pairing,early,
 input wire save, input wire [4:0] save_idx,load_idx,output wire [127:0] saved,''')
    return s,t
def share(s,shared):
    # The top may still read after core busy falls, so read address selection must not reset to Q.
    s=one(s,'reg [127:0] qm[0:63],km[0:63],vm[0:63];','''// 32 Q slots overwritten by the second Q group. 64 K slots become V.
 reg [127:0] qa[0:31],kv[0:63];''')
    s=one(s,'0: qm[rsp_line]<=rd;', '0: ;')
    s=one(s,'1: km[rsp_line]<=rd;', '1: ;')
    s=one(s,'vm[rsp_line]<=rd;', '')
    s=one(s,'qm[{group_id,beat}][16*j+:16]', 'qread[16*j+:16]')
    s=one(s,'wire [127:0] copy_data=vm[{winner[r],h[4:3]}];',"wire [127:0] copy_data=128'd0; // shortcut=0")
    extra=''
    if 'assign rhs_odd=vm' in s:
        s=one(s,"assign rhs_odd=vm[{key_id,beat[2:0],slice_id[0],1'b1}];","assign rhs_odd=odd_read;")
        extra=''' // Logical two-vector V access. Even and odd words in separate physical banks.
 reg [127:0] even_bank[0:31],odd_bank[0:31];
 always @(posedge clk) if(kvwrite) begin
   if(rsp_line[0]) odd_bank[rsp_line[5:1]]<=rd;
   else even_bank[rsp_line[5:1]]<=rd;
 end
 wire [127:0] odd_read=odd_bank[kidx[5:1]];
 wire [127:0] kvread=kidx[0] ? odd_read : even_bank[kidx[5:1]];
'''
        s=one(s,'qa[0:31],kv[0:63];','qa[0:31];')
        idx='v_slice'
    else:
        extra=''' always @(posedge clk) if(kvwrite) kv[rsp_line]<=rd;
 wire [127:0] kvread=kv[kidx];
'''
        idx='slice_id'
    orig=next(x for x in s.splitlines() if x.startswith(' assign rhs=pv?vm'))
    bypass='(hit_k ? rd : kvread)' if 'hit_k' in orig else 'kvread'
    s=one(s,orig,' assign rhs=pv ? kvread : '+bypass+';')
    a=''' wire qwrite=run && rsp_valid && rsp_kind==0;
 wire kvwrite=run && rsp_valid && rsp_kind!=0;
 wire [5:0] kidx=pv ? {key_id,beat[2:0],'''+idx+'''} : {key_id,beat};
'''+extra
    if shared:
        a+=''' wire consume_q=run && !pv;
 wire [4:0] qidx=consume_q ? beat : load_idx;
 wire [127:0] qread=qa[qidx];
 assign saved=qread;
 always @(posedge clk) if(qwrite || (rst_n && save))
   qa[qwrite ? rsp_line[4:0] : save_idx]<=qwrite ? rd : wd;
`ifndef SYNTHESIS
 always @(posedge clk) if(rst_n && save && (consume_q || qwrite))
     $fatal(1,"shared QA has not drained");
`endif
'''
    else:
        a+=''' wire [127:0] qread=qa[beat];
 always @(posedge clk) if(qwrite) qa[rsp_line[4:0]]<=rd;
'''
    a+='''`ifndef SYNTHESIS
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
         if(!HITQ && (!q_ok[{group_id,beat}] || qread!==q_shadow[{group_id,beat}])) $fatal(1,"Q owner");
         if(!HITK && (!k_ok[kidx] || kvread!==k_shadow[kidx])) $fatal(1,"K owner");
       end else begin
         if(!v_ok[kidx] || rhs!==v_shadow[kidx]) $fatal(1,"V owner");
         ODD_CHECK
       end
     end
   end
 end
`endif
'''
    a=a.replace('HITQ','hit_q' if 'wire hit_q' in s else "1'b0").replace('HITK','hit_k' if 'wire hit_k' in s else "1'b0")
    a=a.replace('ODD_CHECK', '''if(split && (!v_ok[kidx+1] || rhs_odd!==v_shadow[kidx+1])) $fatal(1,"V odd owner");''' if idx=='v_slice' else '')
    s=one(s,' for(j=0;j<8;j=j+1) begin:transpose',a+' for(j=0;j<8;j=j+1) begin:transpose')
    return s
def banked(s):
    # Write row i, column k to bank i XOR k, at address (group,key,i).
    # Each bank reads its unique row (bank XOR k). A second XOR selects the lane.
    s=one(s,'reg [127:0] weights[0:31];','wire [127:0] skew_p;')
    s=one(s,'weights[{orig[3],key_id,orig[2:0]}][beat[2:0]*16+:16]', 'skew_p[(orig[2:0]^beat[2:0])*16+:16]')
    s=one(s,"assign need0[j]=a!=0 && weights[{sq,1'b0,sr}][j*16+:16]!=0;","assign need0[j]=1'b0; // no pruning, no packing, all V fetched")
    s=one(s,'       weights[{sq,sk,sr}]<=p;','')
    return one(s,' wire [127:0] p;', ''' wire [127:0] p;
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
`endif''')
def apply(src,d,opts):
    assert set(opts)<=set('kv fold shared xor flat nr ps'.split())
    s=(src/'rtl/direct4.sv').read_text()
    t=(src/'rtl/course381.sv').read_text()
    for req in [".vpolicy(2'd0)",".packing(2'd0)",".shortcut(2'd0)",".prune(1'b0)",".allow(1'b1)"]:
        assert req in t
    if 'fold' in opts or 'shared' in opts:s,t=fold(s,t,'shared' in opts)
    if 'kv' in opts or 'shared' in opts:s=share(s,'shared' in opts)
    if 'xor' in opts:s=banked(s)
    if 'ps' in opts:
        from partial import install
        s=install(s,one)
    if 'flat' in opts:
        s=one(s,'reg [167:0] denom[0:1],recip[0:1];','reg [20:0] denom[0:15];')
        s=s.replace('denom[dtag[3]][dtag[2:0]*21+:21]','denom[dtag]').replace('denom[sq][sr*21+:21]','denom[{sq,sr}]')
        s=one(s,'denom[h[5]][h[2:0]*21+:21]','denom[r]')
    d.mkdir();shutil.copytree(src/'rtl',d/'rtl')
    for f in ['synth.f','design.xdc']:shutil.copyfile(B/f,d/f)
    (d/'rtl/direct4.sv').write_text(s);(d/'rtl/course381.sv').write_text(t)
    if 'nr' in opts:
        mask=re.search(r'PIPE_END=(16.h[0-9a-f]+)',(src/'rtl/div.sv').read_text())
        txt=(P/'control/nonrestore.sv').read_text()
        (d/'rtl/div.sv').write_text(txt.replace("16'haaaa",mask[1] if mask else "16'hffff"))
