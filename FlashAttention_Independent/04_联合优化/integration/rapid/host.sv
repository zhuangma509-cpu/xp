`timescale 1ns/1ps
// Exercise the real host pins. No hierarchical access to memory or core state.
// The only internal observation point is the SRAM bus between core and shell.
module host;
reg clk=0,rst_n=0,start=0,host_en=0,host_we=0;
reg [10:0] host_addr=0;
reg [15:0] host_wdata=0;
wire busy,done,host_ready;
wire [15:0] host_rdata;
fa_sram_top shell(.*);
always #7 clk=!clk;
reg [15:0] data [0:2047];
reg [1535:0] seen;
integer pf,xf,of,tf,total,row,id,cut,phase,again;
integer nw,nr,i,rc,c,first,last,tick=0,at,prev_at,num_ok=0,num_cut=0,num_rep=0;
always @(posedge clk) tick<=tick+1;

task automatic idle_bus;
    if({shell.en,shell.wr}!==9'b0) $fatal(1,"id=%d c=%d illegal access",id,c);
endtask

task automatic load;
    integer j;
    begin
        host_en=1;host_we=1;
        // Before partial writes, seed every output with complement of its expected word.
        for(j=0;j<(cut?2048:1536);j=j+1) begin
            host_addr=j;host_wdata=j<1536?data[j]:~data[j];
            @(posedge clk);
            idle_bus();
            if({busy,done,host_ready,host_rdata}!==19'h10000) $fatal(1,"id=%d load a=%d",id,j);
            @(negedge clk);
        end
    end
endtask

task automatic readback(input integer interrupted);
    integer j;
    reg [15:0] expected;
    begin
        host_en=1; host_we=0; start=0;
        for(j=0;j<2048;j=j+1) begin
            // Read O first, then recheck all input words against blocked host writes.
            host_addr=(1536+j)%2048;
            expected=(interrupted && j>=8*nw && j<512)?~data[host_addr]:data[host_addr];
            @(posedge clk); idle_bus();
            if({busy,done,host_ready}!=={1'b0,(!interrupted && j==0),1'b1} || host_rdata!==expected)
                $fatal(1,"id=%d interrupted=%d a=%d read=%h expected=%h",id,interrupted,host_addr,host_rdata,expected);
            if(!interrupted && j<512) $fdisplay(of,"%04h",host_rdata);
            @(negedge clk);
        end
    end
endtask

task automatic examine;
    integer lane,a;
    reg [15:0] val;
    begin
        if((^shell.en)===1'bx || (^shell.wr)===1'bx ||
            (shell.en!=0 && shell.en!=255) || (shell.wr && shell.en!=255) ||
            ((c>=2 && c<=193) != (shell.en==255 && !shell.wr)))
            $fatal(1,"id=%d c=%d en=%h wr=%b",id,c,shell.en,shell.wr);
        if(shell.en==255) begin
            if((^shell.addr)===1'bx) $fatal(1,"id=%d c=%d unknown address",id,c);
            for(lane=0;lane<8;lane=lane+1) begin
                a=shell.addr[11*lane+:11];
                val=shell.wr?shell.wd[16*lane+:16]:shell.rd[16*lane+:16];
                if(val!==data[a]) $fatal(1,"id=%d c=%d lane=%d a=%d actual=%h expected=%h",id,c,lane,a,val,data[a]);
                if(shell.wr) begin
                    if(a!=1536+8*nw+lane) $fatal(1,"id=%d c=%d lane=%d write a=%d",id,c,lane,a);
                end else begin
                    if(a>=1536 || seen[a]!==0) $fatal(1,"id=%d c=%d lane=%d read a=%d",id,c,lane,a);
                    seen[a]=1;
                end
            end
            if(shell.wr) begin
                if(nw==0) first=c;
                last=c; nw=nw+1;
            end else nr=nr+1;
            if(row==0 || cut>0 || id==147) $fdisplay(tf,"%0d %0d %0d %0d %b %h %h",row,id,at,c,shell.wr,shell.addr,shell.wr?shell.wd:shell.rd);
        end
    end
endtask

task automatic compute(input integer limit,input integer adjacent);
    begin
        nw=0;nr=0;seen=0;first=0;last=0;
        prev_at=at;at=tick+1;
        if(adjacent && at-prev_at!=320) $fatal(1,"id=%d II=%d",id,at-prev_at);
        for(c=1;c<=limit;c=c+1) begin
            // A conflicting host request on acceptance, all busy cycles and final commit.
            // Extra starts while busy include the last cycle.
            start=(c==1 || c==2 || c==122 || c==194 || c==320);
            host_en=1;host_we=c[0];
            host_addr=(id+29*c)%2048; host_wdata=~data[host_addr];
            @(posedge clk);
            if({busy,done,host_ready,host_rdata}!=={(c!=1),(adjacent!=0 && c==1),17'd0})
                $fatal(1,"id=%d c=%d blocked host control",id,c);
            examine();
            #1;
            if({busy,done}!==((c==320)?2'b01:2'b10)) $fatal(1,"id=%d c=%d completion",id,c);
            @(negedge clk);
        end
        start=0;
        if(limit==320) begin
            if(nr!=192 || seen!=='1 || nw!=64 || first!=194 || last!=320)
                $fatal(1,"id=%d reads=%d writes=%d first=%d last=%d",id,nr,nw,first,last);
            num_ok=num_ok+1;
            if(adjacent) num_rep=num_rep+1;
        end
        $display("RUN %0d %0d %0d %0d %0d %0d %0d %0d %0d",row,id,at,limit,adjacent,nr,nw,first,last);
    end
endtask

task automatic interrupt;
    integer j;
    begin
        if(phase) #4;
        start=1;rst_n=0;host_en=1;host_we=1;host_addr=127;host_wdata=~data[127];
        for(j=0;j<(phase?3:1);j=j+1) begin
            @(posedge clk);idle_bus();
            if({host_ready,host_rdata}!==17'd0) $fatal(1,"id=%d reset accepted host",id);
            #1; idle_bus();
            if({busy,done}!==2'b0) $fatal(1,"id=%d reset state",id);
            @(negedge clk);
        end
        if(phase) #2;
        start=0;rst_n=1;
        readback(1);
        num_cut=num_cut+1;
    end
endtask

initial begin
    if(!$value$plusargs("N=%d",total)) $fatal(1,"missing N");
    pf=$fopen("plan.txt","r"); xf=$fopen("vectors.bin","rb");
    of=$fopen("actual.mem","w"); tf=$fopen("trace.log","w");
    if(!pf || !xf || !of || !tf) $fatal(1,"file open");
    repeat(3) @(negedge clk);rst_n=1;
    for(row=0;row<total;row=row+1) begin
        rc=$fscanf(pf,"%d %d %d %d",id,cut,phase,again);
        if(rc!=4 || $fread(data,xf)!=4096) $fatal(1,"row=%d data error",row);
        load();
        if(cut) begin
            compute(cut,0);
            interrupt();
        end
        compute(320,0);
        if(again) compute(320,1);
        readback(0);
        $display("CHECKED %0d %0d %0d %0d %0d",row,id,cut,phase,again);
        if(row%20==0) $fflush();
    end
    $fclose(of);$fclose(tf);$fclose(pf);$fclose(xf);
    $display("PASS rows=%0d complete=%0d aborted=%0d adjacent=%0d",total,num_ok,num_cut,num_rep);
    $finish;
end
endmodule
