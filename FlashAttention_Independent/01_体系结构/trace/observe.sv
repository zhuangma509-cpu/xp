// Independent passive observations of the frozen BASE2 DUT.
// One intervention is explicitly selected per frame via a plan: forced *internal*
// grant inhibition before the output reorder buffer. No SRAM ready/valid is added.
`timescale 1ns/1ps
module observe;
 reg clk=0, rst_n=0, start=0;
 always #5 clk=~clk;
 reg [10:0] q,k,v,o;
 wire busy,done,wr;
 wire [7:0] en;
 wire [87:0] addr;
 wire [127:0] rd,wd;
 flash_attention_top #(.EXP_MODE(1)) dut(
   .clk(clk),.rst_n(rst_n),.start(start),.busy(busy),.done(done),
   .q_base_addr(q),.k_base_addr(k),.v_base_addr(v),.out_base_addr(o),
   .sram_wr_mode(wr),.sram_en(en),.sram_addr(addr),.sram_rdata(rd),.sram_wdata(wd));
 simple_sram_8port #(.ADDR_W(11),.DEPTH(2048)) ram(
   .clk(clk),.wr_mode(wr),.en(en),.addr(addr),.wdata(wd),.rdata(rd));
 reg [15:0] frame[0:2047],old[0:511];
 reg [1535:0] seen;
 integer fd,count,f,qa,ka,va,oa,cut,lo,hi,cy,first,received,delivered,i,j,a,z,idx,stalls,
         misses,highwater,moved,changed,hold,press,paused;
 reg completed;
 task capture;
 begin
   // All fields sampled before the rising edge updates, except *_after.
   $write("C %0d %0d %0d %0d %0d %0d %0d %h %h %0d %0d %0d %0d %0d %0d %0d %0d ",
     f,cy,rst_n,start,dut.core.allow,wr,en,addr,wr?wd:rd,dut.core.returned,dut.core.issue,dut.core.ready,
     dut.core.array.fire,dut.core.array.launch,dut.core.array.finish,dut.core.array.tag,dut.core.beat);
   $write("%h %h %h %0d %0d %0d %h %0d %0d %0d %h ",
     dut.core.lhs,dut.core.rhs,dut.core.array.valid_q[14:0],dut.core.array.push,dut.core.array.row_tag,
     dut.core.array.row_num,dut.core.array.aligned,dut.core.pop,dut.core.tag,dut.core.row,dut.core.result);
`ifdef OTHER_SM
   $write("0 0 0 0 0 0 0 0 0 0 0 %h %0d %0d %0d %0d %h %h ",dut.core.p,dut.core.sv,dut.core.sq,
     dut.core.sk,dut.core.sr,dut.core.a,dut.core.dval);
`else
   $write("%0d %0d %0d %0d %0d %0d %0d %0d %0d %h %h %h %0d %0d %0d %0d %h %h ",
     dut.core.smgo,dut.core.smtag,dut.core.sm.count,dut.core.sm.live[0],dut.core.sm.meta[0][3],
     dut.core.sm.meta[0][2:0],dut.core.sm.tag_qb,dut.core.sm.tag_kv,dut.core.sm.live[4],
     dut.core.sm.dif,dut.core.sm.result,dut.core.p,dut.core.sv,dut.core.sq,
     dut.core.sk,dut.core.sr,dut.core.a,dut.core.dval);
`endif
   $write("%0d %0d %0d %0d %0d %0d %h %h %0d %h %0d %0d %0d %0d %0d %0d %0d %h ",
     dut.core.take,dut.core.head,dut.core.part,dut.core.ce,dut.core.live[1],dut.core.ids[1],
     dut.core.merged,dut.core.d2,dut.core.live[17],dut.core.norm,
     dut.core.wr,dut.core.target,dut.incoming,dut.bypass,dut.store,dut.retire,dut.head,dut.wd);
   #1;
   $display("%0d %0d %0d %0d %h %h %h",busy,done,dut.core.array.reserved,dut.core.array.filled,
     dut.core.fvalid,dut.core.svalid,dut.valid);
 end
 endtask
 initial begin
  repeat(4) @(negedge clk);
  fd=$fopen("plan.txt","r");
  if(fd==0 || $fscanf(fd,"%d",count)!=1) $fatal(1,"no plan");
  for(f=0;f<count;f=f+1) begin
   if($fscanf(fd,"%d %d %d %d %d %d %d",qa,ka,va,oa,cut,lo,hi)!=7) $fatal(1,"bad plan");
   $readmemh($sformatf("frame%0d.mem",f),frame);
   // Zero-time test fixture. No reload cycles enter the measured start interval.
   // Do not touch O between frames.
   for(i=0;i<512;i=i+1) begin
     ram.mem[qa+i]=frame[i]; ram.mem[ka+i]=frame[512+i]; ram.mem[va+i]=frame[1024+i];
     old[i]=ram.mem[oa+i];
   end
   if(busy!==0) $fatal(1,"prestart busy");
   $display("ACCEPT_NEXT f=%0d edge_ns=%0d",f,$time+5);
   rst_n=1; start=1; q=qa; k=ka; v=va; o=oa;
   cy=0; first=0; received=0; delivered=0; completed=0; seen=0; stalls=0;
   misses=0; highwater=0; moved=0; changed=0; hold=0; press=0; paused=0;
   while(!completed && cy<1200) begin
    cy=cy+1;
    if(cy>1) begin
     start=(cy==41 || cy==211 || cy==345);
     q=qa+cy; k=ka-cy; v=va+1; o=oa+241;
    end
    if(cy==cut) rst_n=0;
    if(cy==lo) force dut.core.allow=1'b0;
    if(cy==hi+1 && hi>0) release dut.core.allow;
    @(posedge clk);
    if(^({wr,en,dut.core.allow})===1'bx || (en!==0 && en!==255))
      $fatal(1,"ctrl f=%0d cycle=%0d",f,cy);
    if((!rst_n || cy==1) && (wr || en!=0)) $fatal(1,"access on reset/start");
    if(wr && !en) $fatal(1,"disabled write");
    if(cy>1 && (busy!==1 || done!==0)) $fatal(1,"busy/done f=%0d t=%0d",f,cy);
    if(dut.core.take && !dut.core.ce) $fatal(1,"take during stall");
    if(!dut.core.ce) stalls=stalls+1;
    if(dut.core.issue && !dut.core.ready) press=press+1;
    if(dut.core.rv && !dut.core.accept) paused=paused+1;
    if(!dut.core.allow && dut.core.wr) $fatal(1,"ungranted internal write");
    if(!dut.core.allow && wr) moved=moved+1;
    if(en) begin
     if((^addr)===1'bx || (^(wr?wd:rd))===1'bx) $fatal(1,"unknown bus");
     for(j=0;j<8;j=j+1) begin
      a=addr[j*11+:11];
      if(wr) begin
       if(!first) first=cy;
       if(a!=oa+delivered || delivered>=512 || wd[16*j+:16]!==frame[1536+delivered])
        $fatal(1,"write f=%0d cy=%0d lane=%0d a=%0d expected_a=%0d expect=%04x got=%04x",
         f,cy,j,a,oa+delivered,frame[1536+delivered],wd[16*j+:16]);
       delivered=delivered+1;
      end else begin
       if(a>=qa && a<qa+512) idx=a-qa;
       else if(a>=ka && a<ka+512) idx=a-ka+512;
       else if(a>=va && a<va+512) idx=a-va+1024;
       else $fatal(1,"read outside input");
       if(seen[idx] || rd[16*j+:16]!==frame[idx]) $fatal(1,"bad read");
       seen[idx]=1; received=received+1;
      end
     end
    end
    capture;
    if(!rst_n) begin
     if({busy,done}!==2'b00 || dut.valid!==0) $fatal(1,"reset");
     completed=1;
    end else if(delivered==512) begin
     if({busy,done}!==2'b01 || !(&seen)) $fatal(1,"finish");
     completed=1;
    end else if({busy,done}!==2'b10) $fatal(1,"early stop");
    if(cy==1 && {dut.core.q,dut.core.k,dut.core.v,dut.base}!=={q,k,v,o}) $fatal(1,"base");
    @(negedge clk);
   end
   if(!completed || (cut>0 && cy!=cut)) $fatal(1,"timeout/abort");
   for(i=0;i<512;i=i+1) begin
     if(i<delivered) begin
       if(ram.mem[oa+i]!==frame[1536+i]) $fatal(1,"readback");
       if(old[i]!==frame[1536+i]) changed=changed+1;
     end else if(ram.mem[oa+i]!==old[i]) $fatal(1,"abort modified suffix");
   end
   $display("END %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",f,cy,first,received,delivered,
     cut,stalls,press,paused,moved,changed);
  end
  start=0;
  @(posedge clk); #1;
  if({busy,done,wr,en}!==0) $fatal(1,"idle");
  $display("PASS %0d frames including aborts",count); $finish;
 end
endmodule
