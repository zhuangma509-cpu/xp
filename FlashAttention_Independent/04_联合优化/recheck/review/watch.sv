`timescale 1ns/1ps
// Each logical tuple must occur once. Scoreboard operands are generated from Q,K,V and independent P.
module watch;
  parameter integer C=304, N=8;
  reg clk=0, rst_n=0, start=0;
  wire busy,done,wr;
  wire [7:0] en;
  wire [87:0] address;
  wire [127:0] wd,rd;
  reg [10:0] qb,kb,vb,ob;
  reg [15:0] memory[0:2047], vectors[0:N*2304-1];
  flash_attention_top dut(clk,rst_n,start,busy,done,qb,kb,vb,ob,wr,en,address,wd,rd);
  always #5 clk=~clk;
  for(genvar u=0;u<8;u=u+1)
    assign rd[u*16+:16]=en[u]&&!wr ? memory[address[11*u+:11]]:16'hxxxx;
  wire [31:0] product[0:63];
  wire [15:0] ax[0:63],by[0:63];
  wire [36:0] acc[0:63];
  for(genvar i=0;i<8;i=i+1) for(genvar j=0;j<8;j=j+1) begin
    assign product[8*i+j]=dut.core.array.lane[i].pe[j].prod;
    assign ax[8*i+j]=dut.core.array.east[i][i+j];
    assign by[8*i+j]=dut.core.array.south[j][i+j];
    assign acc[8*i+j]=dut.core.array.acc[i][j];
  end
  reg [36:0] want_acc[0:63];
  reg [31:0] want_prod[0:63];
  reg [16383:0] covered;
  reg [2047:0] reads;
  reg [63:0] check_prod,check_acc;
  reg [15:0] x,y;
  integer b,i,j,l,pe,diag,t,key,qrow,col,slice,kpos,id,a,idx,nq,np,nacc,nread,nwrite;
  integer total_good=0,nt=0,interrupted=0,perm=0,offset=0;
  integer base[0:3];
  reg [5:0] prev_t;
  task reset;
    begin
      rst_n=0;start=1;{qb,kb,vb,ob}='x;
      @(posedge clk);
      if({en,wr}!==0) $fatal(1,"bus under reset");
      #1;
      if({busy,done,en,wr}!==0) $fatal(1,"reset failed");
      @(negedge clk);
    end
  endtask
  task play(input integer f, input integer limit);
    integer c;
    begin
      offset=f*2304;
      // Swap addresses between frames and after interruptions. Poison every base immediately after start.
      for(b=0;b<4;b=b+1) base[b]=512*((b+perm)%4);
      perm=perm+1;
      for(b=0;b<4;b=b+1) for(l=0;l<512;l=l+1)
        memory[base[b]+l]=b==3 ? 16'hxxxx:vectors[offset+512*b+l];
      covered=0; reads=0;nread=0;nwrite=0;nq=0;np=0;nacc=0;
      rst_n=1;start=1;qb=base[0];kb=base[1];vb=base[2];ob=base[3];
      for(c=1;c<=limit;c=c+1) begin
        @(posedge clk);
        if(busy!==(c>1) || (c>1 && done!==0)) $fatal(1,"pre-busy frame %0d t %0d",f,c);
        if((^en)===1'bx || (wr!==1'b0 && wr!==1'b1)) $fatal(1,"X bus");
        if(c==1 && {wr,en}!==0) $fatal(1,"start bus");
        if(c>=2 && c<=193 && {wr,en}!==9'h0ff) $fatal(1,"request %0d",c);
        if(c>=194 && {wr,en}!==9'h1ff && {wr,en}!==0) $fatal(1,"invalid write %0d",c);
        if(c==194 && wr!==1'b1) $fatal(1,"first write");
        for(l=0;l<8;l=l+1) if(en[l]) begin
          a=address[l*11+:11];
          if((^a)===1'bx) $fatal(1,"X addr");
          if(wr) begin
            if(a!=base[3]+nwrite || nwrite>=512 || wd[l*16+:16]!==vectors[offset+1536+nwrite])
              $fatal(1,"mismatch frame=%0d c=%0d addr=%0d word=%0d got=%h want=%h",f,c,a,nwrite,wd[l*16+:16],vectors[offset+1536+nwrite]);
            memory[a]=wd[l*16+:16];nwrite=nwrite+1;
          end else begin
            if(a/512==base[3]/512 || reads[a] || (^rd[l*16+:16])===1'bx) $fatal(1,"invalid read");
            reads[a]=1;nread=nread+1;
          end
        end
        check_prod=0;check_acc=0;
        for(i=0;i<8;i=i+1) for(j=0;j<8;j=j+1) begin
          pe=i*8+j; diag=i+j;
          t=c-20-diag;
          if(dut.core.array.valid_q[diag] !== (t>=0 && t<256)) $fatal(1,"valid %0d/%0d",c,diag);
          if(t>=0 && t<256) begin
            if(product[pe]!==want_prod[pe]) $fatal(1,"consumed prod mismatch PE %0d c %0d",pe,c);
            if(dut.core.array.first_q[diag]!==(t%(t<128 ? 16:8)==0) ||
               dut.core.array.last_q[diag]!==((t+1)%(t<128 ? 16:8)==0)) $fatal(1,"acc boundary");
            if(t%(t<128 ? 16:8)==0) want_acc[pe]=0;
            want_acc[pe]=want_acc[pe]+want_prod[pe];
            nacc=nacc+1; check_acc[pe]=1;
          end
          t=c-19-diag;
          if(t>=0 && t<256) begin
            if(t<128) begin
              qrow=8*((t/32)%2)+i;key=8*((t/16)%2)+j;col=(t/64)*16+(t%16);
              x=vectors[offset+32*qrow+col];
              y=vectors[offset+512+32*key+col];
              id=32*(16*qrow+key)+col;nq=nq+1;
            end else begin
              kpos=t-128;key=8*((kpos/8)%2)+(kpos%8);slice=(kpos/16)%4;
              qrow=kpos<64 ? i:8+4*(slice/2)+2*(i/4)+i%2;
              col=kpos<64 ? 8*slice+j:16*(slice%2)+8*((i/2)%2)+j;
              x=vectors[offset+2048+16*qrow+key];
              y=vectors[offset+1024+32*key+col];
              id=8192+32*(16*qrow+key)+col;np=np+1;
            end
            if(covered[id]!==0 || {ax[pe],by[pe]}!=={x,y} || (^({x,y}))===1'bx)
              $fatal(1,"frame %0d c %0d PE %0d tuple %0d got %h %h exp %h %h",f,c,pe,id,ax[pe],by[pe],x,y);
            covered[id]=1;
            check_prod[pe]=1;
            want_prod[pe]=x*y;
          end
        end
        #1;
        if(busy!==(c<C) || done!==(c==C)) $fatal(1,"post flags %0d",c);
        if($test$plusargs("force_wrong_product") && c==111) force dut.core.array.lane[6].pe[5].prod=0;
        for(pe=0;pe<64;pe=pe+1) begin
          if(check_prod[pe] && product[pe]!==want_prod[pe])
            $fatal(1,"prod PE=%0d c=%0d actual=%h expected=%h",pe,c,product[pe],want_prod[pe]);
          if(check_acc[pe] && acc[pe]!==want_acc[pe])
            $fatal(1,"acc PE=%0d c=%0d actual=%h expected=%h",pe,c,acc[pe],want_acc[pe]);
        end
        @(negedge clk);
        {qb,kb,vb,ob}='x;
        start=(c%7==2 || c>=C-3);
      end
      if(limit==C) begin
        if({&covered}!==1'b1 || nq!=8192 || np!=8192 || nacc!=16384 || nread!=1536 || nwrite!=512 || !wr && done!==1'b1)
          $fatal(1,"incomplete");
        total_good=total_good+1;
      end else interrupted=interrupted+1;
      $display("FRAME %0d C=%0d QK=%0d PV=%0d ACC=%0d R=%0d W=%0d",f,limit,nq,np,nacc,nread,nwrite);
      if(limit<C) reset;
    end
  endtask
  initial begin
    $readmemh("cases.mem",vectors);
    reset;
    for(nt=0;nt<N;nt=nt+1) play(nt,C);
    play(0,1); play(1,C); play(2,18); play(3,C); play(4,19); play(5,C);
    play(6,107); play(1,C); play(4,123); play(7,C); play(7,130); play(3,C);
    play(0,146); play(5,C); play(4,154); play(6,C); play(3,163); play(0,C);
    play(1,170); play(2,C); play(5,177); play(4,C); play(1,193); play(6,C);
    play(1,194); play(4,C); play(3,210); play(5,C); play(6,274); play(2,C);
    play(5,289); play(7,C); play(0,C-1); play(1,C);
    start=0; @(posedge clk); #1;
    if({done,busy,en,wr}!==0) $fatal(1,"postdone");
    $display("PASS complete=%0d interrupted=%0d",total_good,interrupted);
    $finish;
  end
endmodule
