`timescale 1ns/1ps
// Four-state pin-level observer. The host preloads via the teacher SRAM array
// between edges for legal adjacent starts. This does not model host bandwidth.
module protocol #(parameter integer C=0, N=0, RUNS=0, SPLIT=0);
    reg clk=0, rst_n=0, start=0;
    reg [10:0] qi=0,ki=0,vi=0,oi=0;
    wire busy0,done,wr;
    wire [7:0] en0;
    wire [87:0] addr0;
    wire [127:0] wd0,rd;
    flash_attention_top
`ifdef EXPLICIT_ONE
      #(.EXP_MODE(1))
`endif
      dut(.clk(clk),.rst_n(rst_n),.start(start),.busy(busy0),.done(done),
          .q_base_addr(qi),.k_base_addr(ki),.v_base_addr(vi),.out_base_addr(oi),
          .sram_wr_mode(wr),.sram_en(en0),.sram_addr(addr0),.sram_wdata(wd0),.sram_rdata(rd));
    integer entry,id,cyc,cut,phase,q,k,v,o,nr,nw;
`ifdef INJECT
    integer fault;
    wire final_write = wr && nw==63;
    wire [87:0] addr = (fault==1 && final_write) ? {addr0[76:66],addr0[87:77],addr0[65:0]} :
                       (fault==6 && cyc==12) ? {addr0[87:1],1'bx} : addr0;
    wire [7:0] en = (fault==2 && final_write) ? 8'h7f : en0;
    wire [127:0] wd = (fault==3 && wr) ? {wd0[127:1],1'bx} :
                      (fault==7 && wr) ? wd0^128'h1 : wd0;
    wire busy = (fault==4 && cyc==13) ? 1'bz : busy0;
`else
    wire [87:0] addr=addr0;
    wire [7:0] en=en0;
    wire [127:0] wd=wd0;
    wire busy=busy0;
`endif
    simple_sram_8port #(.ADDR_W(11),.DATA_W(16),.DEPTH(2048)) ram(
        .clk(clk),.wr_mode(wr),.en(en),.addr(addr),.wdata(wd),.rdata(rd));
    always #5 clk=~clk;
    integer tick=0;
    always @(posedge clk) tick <= tick+1;
    integer wf,xf,yf,pf,bf,rf,write_cycle[0:63],launch,stops,finished,held,prior_o,prev_done,pulses;
    reg [15:0] x[0:1535], y[0:511], last_o[0:511];
    reg [2047:0] seen;
    task automatic fetch;
        integer i,a,seq;
        begin
            if ($fscanf(pf,"%d%d%d%d%d%d%d%d",seq,id,q,k,v,o,cut,phase)!=8 ||
                seq!==entry || id<0 || id>=N || cut<0 || cut>=C || phase<0 || phase>1)
                $fatal(1,"bad plan entry=%0d",entry);
            if(q%512 || k%512 || v%512 || o%512 || q<0 || k<0 || v<0 || o<0 ||
               q>1536 || k>1536 || v>1536 || o>1536 ||
               q==k || q==v || q==o || k==v || k==o || v==o)
                $fatal(1,"invalid map entry=%0d",entry);
            if($fseek(xf,3072*id,0)!=0 || $fseek(yf,1024*id,0)!=0 ||
               $fread(x,xf)!=3072 || $fread(y,yf)!=1024)
                $fatal(1,"bad input id=%0d",id);
            for (i=0; i<512; i=i+1) begin
                ram.mem[q+i]=x[i];
                ram.mem[k+i]=x[i+512];
                ram.mem[v+i]=x[i+1024];
                if(held) begin
                    if(o!=prior_o || ram.mem[o+i]!==last_o[i])
                        $fatal(1,"restart lost previous O id=%0d word=%0d",id,i);
                end else ram.mem[o+i]=~y[i];
            end
            qi=q;ki=k;vi=v;oi=o;
            start=1;
            if(held && phase) #2;
            rst_n=1;
        end
    endtask

    task automatic bus;
        integer lane,a,m,b,off,stride,r,coord,base;
        reg should_read,should_write;
        reg [15:0] actual,want;
        begin
            should_read=cyc>=2 && cyc<=193;
            should_write=nw<64 && cyc==write_cycle[nw];
            if(should_read && should_write) $fatal(1,"schedule conflict");
            if(wr!==should_write || en!==((should_write||should_read)?8'hff:8'h00))
                $fatal(1,"direction/en entry=%0d id=%0d c=%0d wr=%b en=%h",entry,id,cyc,wr,en);
            if(en===8'hff) begin
                $fdisplay(bf,"%0d %0d %0d %b %022h %032h",entry,id,cyc,wr,addr,wr?wd:rd);
                if((^addr)===1'bx || (^(wr?wd:rd))===1'bx)
                    $fatal(1,"X/Z transfer entry=%0d id=%0d c=%0d addr=%h data=%h",entry,id,cyc,addr,wr?wd:rd);
                if(wr) begin
                    m=3; off=8*nw; stride=1; base=o;
                end else begin
                    r=nr;
                    if(r>=192) $fatal(1,"extra read");
                    if(r<128) begin
                        // Q0 K0 K1 Q1 by group, and by d-half for split kernels.
                        b=(r/(SPLIT?16:32))%4;
                        m=(b==1 || b==2);
                        stride=32;
                        off=256*(b/2)+(SPLIT?16*(r/64)+r%16:r%32);
                    end else begin
                        m=2;stride=1;
                        if(SPLIT) off=256*((r/8)%2)+32*(r%8)+8*((r-128)/16);
                        else if(r<160) off=8*(r-128);
                        else off=256+32*(r%8)+8*((r-160)/8);
                    end
                    base=(m==0?q:(m==1?k:v));
                end
                for(lane=0;lane<8;lane=lane+1) begin
                    a=addr[11*lane+:11];
                    coord=off+stride*lane;
                    actual=wr?wd[16*lane+:16]:rd[16*lane+:16];
                    want=wr?y[coord]:x[512*m+coord];
                    if(coord>=512 || coord<0 || a!=base+coord || seen[a]!==0)
                        $fatal(1,"address entry=%0d id=%0d c=%0d lane=%0d got=%0d expected=%0d seen=%b",entry,id,cyc,lane,a,base+coord,seen[a]);
                    if(actual!==want)
                        $fatal(1,"payload entry=%0d id=%0d c=%0d lane=%0d addr=%0d got=%h expected=%h",entry,id,cyc,lane,a,actual,want);
                    seen[a]=1'b1;
                end
                if(wr) nw=nw+1; else nr=nr+1;
            end
        end
    endtask

    task automatic snapshot;
        integer i;
        reg [15:0] want;
        begin
            if(!cut && (seen!=='1 || nr!=192 || nw!=64 || cyc!=C)) $fatal(1,"incomplete");
            for(i=0;i<512;i=i+1) begin
                want=(i<8*nw)?y[i]:~y[i];
                last_o[i]=ram.mem[o+i];
                $fwrite(rf,"%04h",last_o[i]);
                if(last_o[i]!==want)
                    $fatal(1,"snapshot entry=%0d id=%0d word=%0d got=%h expected=%h",entry,id,i,last_o[i],want);
            end
            $fdisplay(rf,"");
        end
    endtask

    task automatic execute;
        integer i;
        begin
            fetch();
            launch=tick+1;
            nr=0;nw=0;seen='0;pulses=0;cyc=0;
            do begin
                cyc=cyc+1;
                @(posedge clk);
                if(busy!==(cyc>1) || done!==((cyc==1) && prev_done))
                    $fatal(1,"state entry=%0d id=%0d c=%0d busy=%b done=%b",entry,id,cyc,busy,done);
                if(cyc>1 && start) pulses=pulses+1;
                bus();
                #1;
                if(busy!==(cyc<C) || done!==(cyc==C) || (cyc==C && {wr,en}!==9'b0))
                    $fatal(1,"poststate entry=%0d id=%0d c=%0d busy=%b done=%b",entry,id,cyc,busy,done);
                @(negedge clk);
                // Change every base after acceptance. Include the final retiring edge.
                qi=k;ki=v;vi=o;oi=q;
                start=(cyc==1 || cyc==64 || cyc==write_cycle[0]-1 || cyc==C-1);
            end while(cyc<C && cyc!=cut);
            held=(cut!=0); prev_done=!held;
            if(held) begin
                if(phase) #3;
                start=1; rst_n=0;
                for(i=0;i<(phase?3:1);i=i+1) begin
                    @(posedge clk);
                    if({wr,en}!==9'b0 || busy!==(i==0) || done!==1'b0)
                        $fatal(1,"reset edge entry=%0d id=%0d cut=%0d",entry,id,cut);
                    #1;
                    if({busy,done,wr,en}!==11'b0) $fatal(1,"reset not idle");
                    @(negedge clk);
                end
                stops=stops+1;
                prior_o=o;
            end else finished=finished+1;
`ifdef INJECT
            if(fault==5 && held && nw>0) ram.mem[o]=~ram.mem[o];
`endif
            snapshot();
            $display("FRAME %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",entry,id,launch,q,k,v,o,cyc,cut,phase,nr,nw,pulses);
        end
    endtask

    integer i;
    initial begin
`ifdef INJECT
        if(!$value$plusargs("FAULT=%d",fault)) $fatal(1,"missing fault");
`endif
        if(C<256 || N<1 || RUNS<1 || dut.EXP_MODE!==1 ||
            dut.core.E!==1 ||
            dut.core.sm.E!==1 ||
            dut.core.sm.g_lane[0].u_lane.E!==1 ||
            dut.core.sm.g_lane[1].u_lane.E!==1 ||
            dut.core.sm.g_lane[2].u_lane.E!==1 ||
            dut.core.sm.g_lane[3].u_lane.E!==1) $fatal(1,"configuration");
        xf=$fopen("qkv.u16be","rb");yf=$fopen("expected.u16be","rb");
        pf=$fopen("plan.txt","r");wf=$fopen("writes.txt","r");
        rf=$fopen("snapshot.hex","w");bf=$fopen("beats.log","w");
        if(!xf || !yf || !pf || !wf || !rf || !bf) $fatal(1,"file open");
        for(i=0;i<64;i=i+1)
            if($fscanf(wf,"%d",write_cycle[i])!=1 || write_cycle[i]<=193 ||
               (i>0 && write_cycle[i]<=write_cycle[i-1])) $fatal(1,"write plan");
        if(write_cycle[63]!=C) $fatal(1,"last write");
        stops=0;finished=0;held=0;prev_done=0;cyc=0;
        repeat(4) begin
            @(posedge clk); #1;
            if({busy,done,wr,en}!==11'b0) $fatal(1,"cold reset not idle");
            @(negedge clk);
        end
        for(entry=0;entry<RUNS;entry=entry+1) execute();
        if(held) $fatal(1,"missing recovery");
        start=0;
        repeat(4) begin
            @(posedge clk); #1;
            if({busy,done,wr,en}!==11'b0) $fatal(1,"linger");
            @(negedge clk);
        end
        $fclose(xf);$fclose(yf);$fclose(pf);$fclose(wf);$fclose(rf);$fclose(bf);
        $display("PASS complete=%0d interrupted=%0d",finished,stops);
        $finish;
    end
endmodule
