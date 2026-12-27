`timescale 1ns/1ps
// 05 PE checker. Timing derived from the fixed issue train, never learned from the DUT.
// Source design is unchanged. Unless otherwise stated sample on the active edge before NBA.
`define E dut.core
`define A dut.core.array
module watch #(parameter integer N=16,C=304, F=19, Q=16, FIFO=0, DUAL=1);
  localparam integer T0=(FIFO ? 190 : (Q==16 ? 171:187));
  localparam integer R0=F+Q+8+FIFO, R1=F+128+16+FIFO;
  localparam integer S0=R0+(Q==16 ? 65:0);
  reg clk=0,rst_n=0,start=0;
  wire busy,done,wr;
  wire [7:0] en;
  wire [87:0] addr;
  wire [127:0] wd,rd;
  flash_attention_top
`ifdef EXPLICIT_ONE
    #(.EXP_MODE(1))
`endif
    dut(clk,rst_n,start,busy,done,11'd0,11'd512,11'd1024,11'd1536,wr,en,addr,wd,rd);
  simple_sram_8port #(.ADDR_W(11),.DATA_W(16),.DEPTH(2048)) ram(clk,wr,en,addr,wd,rd);
  always #5 clk=~clk;
  wire [1023:0] ax,by;
  wire [2047:0] prod;
  wire [2559:0] acc;
  for(genvar i=0;i<8;i=i+1) for(genvar j=0;j<8;j=j+1) begin
    localparam integer P=8*i+j;
    assign ax[16*P+:16]=`A.east[i][i+j];
    assign by[16*P+:16]=`A.south[j][i+j];
    assign prod[32*P+:32]=`A.lane[i].pe[j].prod;
    assign acc[40*P+:40]={3'd0,`A.acc[i][j]};
  end
  reg [15:0] x[0:N*2304-1]; // Q K V Y P
  reg [36:0] dot[0:N*1808-1]; // 256 low, 256 high, 256 full, PV0, PV1, 16 alpha
  reg [15:0] ids[0:N-1];
  reg [16383:0] seen;
  reg [2047:0] bus_seen;
  reg [127:0] slice_seen,part_seen;
  reg [3:0] posted;
  reg [31:0] refprod[0:63];
  reg [36:0] refacc[0:63];
  reg [63:0] op_mask,acc_mask;
  integer cnt[0:63],starts[0:63],ends[0:63];
  integer id,c,b,db,fd,frame,nq,np,na,nr,nw,rawq,rawpv,nscore,nsm,ntake,nodd,ntrain;
  reg [1023:0] ax_pre,by_pre;
  reg [16:0] flags[0:2];

  function automatic integer len(input integer t);
    len=(t<128 ? Q : 8);
  endfunction
  function automatic [4:0] tag(input integer t);
    integer s;
    begin
      s=(t-128)/8;
      if(t<128) tag=4*((t/Q)%4)+(t/Q)/4;
      else tag=16+8*(s/8)+4*(s%2)+(s/2)%4;
    end
  endfunction
  function automatic integer p_row(input integer s, input integer i);
    if(DUAL && s>=8) p_row=8+4*((s/4)%2)+2*(i/4)+i%2;
    else p_row=8*(s/8)+i;
  endfunction
  function automatic integer p_slice(input integer s, input integer i);
    if(DUAL && s>=8) p_slice=2*((s/2)%2)+(i/2)%2;
    else p_slice=(s/2)%4;
  endfunction
  function automatic integer weight_cycle(input integer n);
    integer z;
    begin
      z=n%8;
      if(FIFO) weight_cycle=95+32*(n/8)+z;
      else if(Q==16) begin
        case(n/8)
          0:weight_cycle=119+2*z;
          1:weight_cycle=139+2*z+z/4;
          2:weight_cycle=156+2*z;
          3:weight_cycle=173+2*z+z/4;
          default:weight_cycle=-1;
        endcase
      end else weight_cycle=88+68*(n/16)+4*z+((n/8)%2)*(33+z/2);
    end
  endfunction
  task automatic check_issue;
    integer t,d,k,s,j,sl;
    reg live;
    begin
      t=c-F; live=t>=0 && t<256;
      if(`E.issue!==live || `A.fire!==live || `E.ready!==`E.run ||
         `A.launch!==(live && t%len(t)==0) || `A.finish!==(live && t%len(t)==len(t)-1))
        $fatal(1,"ISSUE id=%0d c=%0d",id,c);
      if(live) begin
        ntrain=ntrain+1;
        if(`A.tag!==tag(t) || `E.job!==(t<128 ? t/Q:128/Q+(t-128)/8))
          $fatal(1,"ISSUE_TAG id=%0d c=%0d",id,c);
`ifdef HALF_QK
        if(`E.ctr!==t%len(t)) $fatal(1,"COUNTER id=%0d c=%0d",id,c);
`else
        if(`E.beat!==t%len(t)) $fatal(1,"COUNTER id=%0d c=%0d",id,c);
`endif
        if(t>=128) begin
          s=(t-128)/8; k=8*(s%2)+t%8; sl=p_slice(s,0);
          if(posted[2*(s/8)+s%2]!==1'b1)
            $fatal(1,"P_NOT_READY id=%0d c=%0d",id,c);
`ifndef B8_FIFO
          if(`E.kidx!==4*k+sl) $fatal(1,"V_INDEX id=%0d c=%0d",id,c);
`endif
          for(j=0;j<8;j=j+1) begin
            if(`A.b[16*j+:16]!==x[b+1024+32*k+8*sl+j])
              $fatal(1,"V_INPUT id=%0d c=%0d lane=%0d",id,c,j);
`ifdef DUAL_V
            if(s>=8) begin
              if(`E.split!==1'b1 || `A.b_odd[16*j+:16]!==x[b+1024+32*k+8*(sl+1)+j])
                $fatal(1,"V_ODD id=%0d c=%0d lane=%0d",id,c,j);
              nodd=nodd+1;
            end
`endif
          end
        end
      end
      for(d=0;d<17;d=d+1) begin
        t=c-F-d-1; live=t>=0 && t<256;
        if(`A.valid_q[d]!==live) $fatal(1,"VALID id=%0d c=%0d d=%0d",id,c,d);
        if(`A.first_q[d]!==(live && t%len(t)==0) || `A.last_q[d]!==(live && t%len(t)==len(t)-1))
          $fatal(1,"BOUNDARY id=%0d c=%0d d=%0d",id,c,d);
        if(live && `A.labels[d]!==tag(t)) $fatal(1,"TOKEN id=%0d c=%0d d=%0d",id,c,d);
      end
    end
  endtask

  task automatic mac_pre;
    integer i,j,p,t,r,k,col,s,idx;
    reg [15:0] a0,b0;
    begin
      op_mask=0;acc_mask=0;
      for(p=0;p<64;p=p+1) begin
        i=p/8; j=p%8; t=c-F-i-j-1;
        if(t>=0 && t<256) begin
          if(prod[32*p+:32]!==refprod[p])
            $fatal(1,"CONSUME id=%0d c=%0d pe=%0d",id,c,p);
          if(t%len(t)==0) begin
            refacc[p]=0;
            starts[p]=starts[p]+1;
          end else if(acc[40*p+:40]!==refacc[p]) $fatal(1,"PRE_ACC id=%0d c=%0d pe=%0d",id,c,p);
          refacc[p]=refacc[p]+refprod[p];
          if(t%len(t)==len(t)-1) ends[p]=ends[p]+1;
          na=na+1;acc_mask[p]=1;
        end
        t=t+1;
        if(t>=0 && t<256) begin
          if(t<128) begin
            r=8*((t/Q/2)%2)+i; k=8*((t/Q)%2)+j; col=(t/Q/4)*Q+(t%Q);
            a0=x[b+32*r+col]; b0=x[b+512+32*k+col]; nq=nq+1;
          end else begin
            s=(t-128)/8; r=p_row(s,i); k=8*(s%2)+t%8; col=8*p_slice(s,i)+j;
            a0=x[b+2048+16*r+k]; b0=x[b+1024+32*k+col]; np=np+1;
          end
          idx=(t<128 ? 0:8192)+32*(16*r+k)+col;
          if(seen[idx]!==0) $fatal(1,"DUP id=%0d c=%0d pe=%0d idx=%0d",id,c,p,idx);
          if(^{a0,b0}===1'bx || {ax[16*p+:16],by[16*p+:16]}!=={a0,b0})
            $fatal(1,"OPERAND id=%0d c=%0d pe=%0d idx=%0d got=%h/%h want=%h/%h",id,c,p,idx,ax[16*p+:16],by[16*p+:16],a0,b0);
          refprod[p]=a0*b0; op_mask[p]=1; seen[idx]=1; cnt[p]=cnt[p]+1;
        end
      end
      ax_pre=ax; by_pre=by;
      flags[0]=`A.valid_q; flags[1]=`A.first_q; flags[2]=`A.last_q;
    end
  endtask

  task automatic mac_post;
    integer p;
    begin
      for(p=0;p<64;p=p+1) begin
        if(op_mask[p] && prod[32*p+:32]!==refprod[p])
          $fatal(1,"PRODUCT id=%0d c=%0d pe=%0d got=%h want=%h",id,c,p,prod[32*p+:32],refprod[p]);
        if(acc_mask[p] && acc[40*p+:40]!==refacc[p])
          $fatal(1,"ACC id=%0d c=%0d pe=%0d got=%h want=%h",id,c,p,acc[40*p+:40],refacc[p]);
      end
      $fdisplay(fd,"M %0d %0d %h %h %h %h %h %h %h %h %h",id,c,flags[0],flags[1],flags[2],op_mask,acc_mask,ax_pre,by_pre,prod,acc);
    end
  endtask
  task automatic check_rows;
    integer t,s,i,j,r,k,idx,sl,owner,u,h,sel,smidx,want_sum;
    reg qraw,praw,score_live,sm_live;
    reg [36:0] expected;
    begin
      qraw=c>=R0 && c<R1 && (c-R0)%Q<8;
      praw=c>=R1 && c<R1+128;
      if(`E.rv!==(qraw||praw) || `E.pop!==(qraw||praw))
        $fatal(1,"ROW_TIMING id=%0d c=%0d",id,c);
      if(qraw || praw) begin
        s=qraw ? (c-R0)/Q:(c-R1)/8;
        i=qraw ? (c-R0)%Q:(c-R1)%8;
        t=qraw ? s*Q:128+s*8;
        if(`E.tag!==tag(t) || `E.row!==i) $fatal(1,"ROW_TAG id=%0d c=%0d",id,c);
        if(qraw) begin
          r=8*((s/2)%2)+i; k=8*(s%2);
          idx=(Q==16 ? 256*(s/4):512)+16*r+k;
          rawq=rawq+1;
        end else begin
          r=p_row(s,i); sl=p_slice(s,i);
          idx=768+512*(s%2)+32*r+8*sl;
          owner=32*(r/8)+8*sl+r%8;
          if(slice_seen[64*(s%2)+owner]!==0 || `E.put!==8*((s/2)%2)+i)
            $fatal(1,"PV_SLOT id=%0d c=%0d",id,c);
`ifdef DUAL_V
          if(`E.pv_owner!==owner)
            $fatal(1,"PV_OWNER id=%0d c=%0d got=%0d want=%0d",id,c,`E.pv_owner,owner);
`else
          if(`E.out_row!==r) $fatal(1,"PV_ROW id=%0d c=%0d",id,c);
`endif
          slice_seen[64*(s%2)+owner]=1;
          rawpv=rawpv+1;
        end
        for(j=0;j<8;j=j+1) begin
          expected=dot[db+idx+j];
          if(^expected===1'bx || `E.result[37*j+:37]!==expected ||
             (qraw && Q==16 && expected>37'd68717379600) ||
             (praw && expected>37'd34358689800))
            $fatal(1,"ROW_VALUE id=%0d c=%0d lane=%0d idx=%0d got=%h want=%h",id,c,j,idx+j,`E.result[37*j+:37],expected);
        end
        $fdisplay(fd,"R %0d %0d %h %h %h",id,c,`E.tag,`E.row,`E.result);
      end
      score_live=c>=S0 && c<S0+4*Q && (c-S0)%Q<8;
      if(`E.cap!==score_live) $fatal(1,"CAP id=%0d c=%0d",id,c);
      if(score_live) begin
        s=(c-S0)/Q; i=(c-S0)%Q; r=8*(s/2)+i; k=8*(s%2);
`ifdef HALF_QK
        if(`E.smtag!==8*s+i) $fatal(1,"HALF_ID id=%0d c=%0d",id,c);
        for(j=0;j<8;j=j+1)
          if(`E.partial[8*s+i][36*j+:36]!==dot[db+16*r+k+j])
            $fatal(1,"HALF_STORE id=%0d c=%0d lane=%0d",id,c,j);
`endif
        for(j=0;j<8;j=j+1) begin
          expected=dot[db+512+16*r+k+j];
          if(^expected===1'bx || `E.sm.scores[37*j+:37]!==expected)
            $fatal(1,"SCORE id=%0d c=%0d lane=%0d got=%h want=%h",id,c,j,`E.sm.scores[37*j+:37],expected);
        end
        $fdisplay(fd,"S %0d %0d %0d %h",id,c,8*s+i,`E.sm.scores);
        nscore=nscore+1;
      end
      sm_live=nsm<32 && c==weight_cycle(nsm);
      if(c>=2 && `E.run && `E.pvalid!==posted) $fatal(1,"P_VALID id=%0d c=%0d",id,c);
      if(`E.sv!==sm_live) $fatal(1,"SM_TIME id=%0d c=%0d",id,c);
      if(sm_live) begin
        s=nsm/8; i=nsm%8; r=8*(s/2)+i; k=8*(s%2);
        if({`E.sq,`E.sk,`E.sr}!==nsm) $fatal(1,"SM_ROW id=%0d c=%0d",id,c);
        want_sum=0;
        for(j=0;j<8;j=j+1) begin
          smidx=b+2048+16*r+k+j;
          if(^x[smidx]===1'bx || `E.p[16*j+:16]!==x[smidx])
            $fatal(1,"WEIGHT id=%0d c=%0d lane=%0d got=%h want=%h",id,c,j,`E.p[16*j+:16],x[smidx]);
          want_sum=want_sum+x[smidx];
        end
        if(`E.sum!==want_sum || (s%2 && `E.a!==dot[db+1792+r]))
          $fatal(1,"NORMALIZATION id=%0d c=%0d",id,c);
        if(i==7) posted[s]=1;
        $fdisplay(fd,"P %0d %0d %h %h %h %h",id,c,{`E.sq,`E.sk,`E.sr},`E.p,`E.sum,`E.a);
        nsm=nsm+1;
      end
      if(`E.take!==(c>=T0 && c<T0+128)) $fatal(1,"TAKE_TIME id=%0d c=%0d",id,c);
      if(`E.take) begin
        h=ntake/2;
        if(DUAL && h>=32) begin
          u=h-32;
          h=32+16*((u/8)%2)+8*(u%2)+4*(u/16)+(u%8)/2;
        end
        sel=2*h+ntake%2;
        if(`E.h!==h || `E.part!==ntake%2 || part_seen[sel]!==0 ||
           slice_seen[h]!==1 || slice_seen[64+h]!==1)
          $fatal(1,"MERGE_ID id=%0d c=%0d got=%0d/%0d want=%0d/%0d",id,c,`E.h,`E.part,h,ntake%2);
        $fdisplay(fd,"T %0d %0d %0d %0d",id,c,`E.h,`E.part);
        part_seen[sel]=1; ntake=ntake+1;
      end
    end
  endtask

  task automatic bus;
    integer lane,a;
    begin
      if(busy!==(c>1) || done!==(frame>0 && c==1) || ^{en,wr}===1'bx)
        $fatal(1,"BUS id=%0d c=%0d",id,c);
      if(c==1 && {wr,en}!==0) $fatal(1,"START id=%0d",id);
      if(c>=2 && c<=193 && {wr,en}!==9'h0ff) $fatal(1,"READ id=%0d c=%0d",id,c);
      if(c>=194 && {wr,en}!==9'h1ff && {wr,en}!==0) $fatal(1,"WRITE id=%0d c=%0d",id,c);
      if(c==C && !wr) $fatal(1,"LAST_WRITE id=%0d c=%0d",id,c);
      for(lane=0;lane<8;lane=lane+1) if(en[lane]) begin
        a=addr[lane*11+:11];
        if(^a===1'bx || bus_seen[a]!==0) $fatal(1,"ADDR id=%0d c=%0d lane=%0d",id,c,lane);
        bus_seen[a]=1;
        if(wr) begin
          if(a!=1536+nw || nw>=512 || ^wd[lane*16+:16]===1'bx || wd[lane*16+:16]!==x[b+1536+nw])
            $fatal(1,"WORD id=%0d c=%0d idx=%0d got=%h want=%h",id,c,nw,wd[lane*16+:16],x[b+1536+nw]);
          nw=nw+1;
        end else begin
          if(a>=1536 || ^rd[lane*16+:16]===1'bx || rd[lane*16+:16]!==x[b+a])
            $fatal(1,"LOAD id=%0d c=%0d lane=%0d",id,c,lane);
          nr=nr+1;
        end
      end
      if(wr) $fdisplay(fd,"W %0d %0d %h %h",id,c,addr,wd);
    end
  endtask

  initial begin
    if(dut.EXP_MODE!==1 || `E.E!==1) $fatal(1,"BIND");
    $readmemh("ids.mem",ids);
    $readmemh("x.mem",x);
    $readmemh("dot.mem",dot);
    fd=$fopen("mac.raw","w");
    if(!fd) $fatal(1,"FILE");
    @(negedge clk); rst_n=1;
    for(frame=0;frame<N;frame=frame+1) begin
      b=frame*2304;db=frame*1808;id=ids[frame];
      if(^id===1'bx) $fatal(1,"FRAME_ID");
      for(integer l=0;l<1536;l=l+1) ram.mem[l]=x[b+l];
      for(integer l=1536;l<2048;l=l+1) ram.mem[l]='x;
      start=1;
      seen=0;bus_seen=0;slice_seen=0;part_seen=0;posted=0;
      nr=0;nw=0;nq=0;np=0;na=0;rawq=0;rawpv=0;nscore=0;nsm=0;ntake=0;nodd=0;ntrain=0;
      for(integer p=0;p<64;p=p+1) begin cnt[p]=0;starts[p]=0;ends[p]=0; end
      for(c=1;c<=C;c=c+1) begin
        @(posedge clk);
        bus;
        check_issue;
        check_rows;
        mac_pre;
        #1;
        if(busy!==(c<C) || done!==(c==C)) $fatal(1,"FLAGS id=%0d c=%0d",id,c);
        mac_post;
        @(negedge clk); start=0;
      end
      for(integer p=0;p<64;p=p+1)
        if(cnt[p]!=256 || starts[p]!=128/Q+16 || ends[p]!=128/Q+16)
          $fatal(1,"PE_COUNT id=%0d pe=%0d",id,p);
      for(integer l=1536;l<2048;l=l+1)
        if(ram.mem[l]!==x[b+l]) $fatal(1,"COMMIT id=%0d addr=%0d",id,l);
      if(seen!=='1 || bus_seen!=='1 || slice_seen!=='1 || part_seen!=='1 || posted!=='1 ||
         nq!=8192 || np!=8192 || na!=16384 || nr!=1536 || nw!=512 || ntrain!=256 ||
         rawq!=1024/Q || rawpv!=128 || nscore!=32 || nsm!=32 || ntake!=128 || nodd!=512*DUAL)
        $fatal(1,"INCOMPLETE id=%0d",id);
      $display("FRAME %0d C=%0d QK=%0d PV=%0d ACC=%0d QROWS=%0d PVROWS=%0d SCORE=%0d P=%0d TAKE=%0d ODD=%0d R=%0d W=%0d",
        id,C,nq,np,na,rawq,rawpv,nscore,nsm,ntake,nodd,nr,nw);
    end
    @(posedge clk); #1;
    if({done,busy,en,wr}!==0) $fatal(1,"END");
    $fclose(fd);
    $display("PASS PE frames=%0d",frame);
    $finish;
  end
endmodule
`undef E
`undef A
