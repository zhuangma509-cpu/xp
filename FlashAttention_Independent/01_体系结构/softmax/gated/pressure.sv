// A test-only intervention on the internal grant. SRAM has no ready signal.
// Inserted idle edge only for reset, otherwise allow back-to-back starts.
`timescale 1ns/1ps
module pressure;
    reg clk=0,start=0,rst_n=0;
    always #5 clk=~clk;
    wire busy,done,wr;
    wire [7:0] en;
    wire [87:0] ad;
    wire [127:0] rd,wd;
    flash_attention_top #(.EXP_MODE(1)) dut(
        .clk(clk),.rst_n(rst_n),.start(start),.busy(busy),.done(done),
        .q_base_addr(11'd0),.k_base_addr(11'd512),.v_base_addr(11'd1024),.out_base_addr(11'd1536),
        .sram_wr_mode(wr),.sram_en(en),.sram_addr(ad),.sram_wdata(wd),.sram_rdata(rd));
    simple_sram_8port #(.ADDR_W(11),.DEPTH(2048)) ram(clk,wr,en,ad,wd,rd);
    reg [15:0] x[0:2047],old[0:511];
    reg [183:0] expected[0:31]; // P, alpha, sum, D
    reg [1023:0] mask;
    reg [1535:0] seen;
    reg [31:0] committed;
    integer count,fp,j,f,id,cut,t,done_frame,reads,writes,a,first,err,smerr,first_bad,actual,goal,ce_off;
    integer c[0:3],v[0:3];
    integer b,n,g;
    initial begin
        repeat (4) @(negedge clk);
        fp=$fopen("plan.txt","r");
        if (!fp || $fscanf(fp,"%d",count)!=1) $fatal(1,"plan");
        for (f=0;f<count;f=f+1) begin
            if ($fscanf(fp,"%d %d %h",id,cut,mask)!=3) $fatal(1,"missing vector");
            $readmemh($sformatf("x%0d.mem",id),x);
            $readmemh($sformatf("sm%0d.mem",id),expected);
            for (j=0;j<1536;j=j+1) ram.mem[j]=x[j];
            for (j=0;j<512;j=j+1) old[j]=ram.mem[1536+j];
            for (j=0;j<4;j=j+1) begin c[j]=0; v[j]=0; end
            rst_n=1; seen=0; committed=0; t=0; done_frame=0;
            reads=0; writes=0; first=0; err=0; smerr=0; first_bad=0; ce_off=0;
            actual=0; goal=0;
            while (!done_frame && t<1023) begin
                t=t+1;
                start=t==1 || t==64 || t==221;
                if (cut==t) rst_n=0;
                if (mask[t]) force dut.core.allow=1'b0;
                else release dut.core.allow;
                @(posedge clk);
                if (busy!==(t!=1) || (t>1 && done!==0) || dut.core.allow!==!mask[t])
                    $fatal(1,"state before edge f%0d t%0d",f,t);
                if (^{en,wr}===1'bx || (en!==0 && en!==255) || (wr && !en))
                    $fatal(1,"bus direction");
                if ((!rst_n || t==1) && en!=0) $fatal(1,"start/reset access");
                if (dut.core.run) begin
                    if (!dut.core.ce) ce_off=ce_off+1;
                    if (dut.core.cap && dut.core.row==0) c[dut.core.tag[3:2]]=t;
                    if (dut.core.sv) begin
                        b={dut.core.sq,dut.core.sk};
                        n=b*8+dut.core.sr;
                        if (committed[n]) $fatal(1,"duplicate SM");
                        committed[n]=1;
                        if (dut.core.sr==7) v[b]=t;
                        if ({dut.core.p,dut.core.a,dut.core.sum,(dut.core.sk?dut.core.dval:21'd0)}!==expected[n])
                            smerr=smerr+1;
                    end
                end
                if (en) for (j=0;j<8;j=j+1) begin
                    a=ad[11*j+:11];
                    if (^ad===1'bx) $fatal(1,"unknown address");
                    if (wr) begin
                        if (a!=1536+writes || writes>=512) $fatal(1,"strict address");
                        if (!writes) first=t;
                        if (wd[16*j+:16]!==x[a]) begin
                            if (!err) begin
                                first_bad=t; actual=wd[16*j+:16]; goal=x[a];
                            end
                            err=err+1;
                        end
                        writes=writes+1;
                    end else begin
                        if (a>=1536 || seen[a] || rd[16*j+:16]!==x[a]) $fatal(1,"read");
                        seen[a]=1; reads=reads+1;
                    end
                end
                #1;
                if (!rst_n) begin
                    if ({busy,done,en,wr}!==0) $fatal(1,"abort");
                    done_frame=1;
                end else if (writes==512) begin
                    if ({busy,done}!==2'b01 || seen!=='1 || committed!=='1) $fatal(1,"finish");
                    done_frame=1;
                end else if ({busy,done}!==2'b10) $fatal(1,"early stop");
                @(negedge clk);
            end
            if (!done_frame || (cut && cut!=t)) $fatal(1,"timeout/abort");
            for (j=0;j<512;j=j+1) begin
                if (j>=writes && ram.mem[1536+j]!==old[j]) $fatal(1,"abort suffix");
                if (j<writes && err==0 && ram.mem[1536+j]!==x[1536+j]) $fatal(1,"readback");
            end
            $display("OBS %0d %0d %0d %0d %0d %0d %0d %0d %0d %04h %04h %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                f,id,cut,t,first,reads,writes,err,first_bad,actual[15:0],goal[15:0],smerr,
                c[0],c[1],c[2],c[3],v[0],v[1],v[2],v[3]);
            $display("CE %0d %0d",f,ce_off);
        end
        release dut.core.allow;
        start=0; rst_n=1;
        @(posedge clk); #1;
        if ({busy,done,en,wr}!==0) $fatal(1,"end");
        $display("COMPLETE %0d",count);
        $finish;
    end
endmodule
