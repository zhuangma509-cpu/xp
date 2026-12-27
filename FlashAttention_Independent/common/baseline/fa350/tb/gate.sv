`timescale 1ps/1ps
// Eight attempts, two discarded partial transactions, six committed frames.
// The external SRAM runs continuously, including while reset is asserted.
module check_course;
    localparam integer PERIOD=14000, IO=2000;
    reg clk=0, rst_n=0, start=0, track=0, active=0;
    wire busy, done, wr;
    wire [7:0] en;
    wire [87:0] addr;
    wire [127:0] wd, rd;
`ifdef RTL
    flash_attention_top #(.EXP_MODE(1)) dut (
`else
    flash_attention_top dut (
`endif
        .clk(clk), .rst_n(rst_n), .start(start), .busy(busy), .done(done),
        .q_base_addr(11'd0), .k_base_addr(11'd512), .v_base_addr(11'd1024),
        .out_base_addr(11'd1536), .sram_wr_mode(wr), .sram_en(en),
        .sram_addr(addr), .sram_wdata(wd), .sram_rdata(rd)
    );
    simple_sram_8port #(.ADDR_W(11),.DATA_W(16),.DEPTH(2048)) ram (
        .clk(clk),.wr_mode(wr),.en(en),.addr(addr),.wdata(wd),.rdata(rd)
    );
    integer inf, plan, outf, busf, seqno, id, cut, n, cyc, i, j, a, q, k, v, w, last, complete, aborted;
    reg [2047:0] seen;
    reg [15:0] val;
    reg [7:0] check_en;
    reg [87:0] check_addr;
    reg [127:0] check_wd;
    reg check_wr, check_busy, check_done;
    time t_edge;
    initial begin
        // Defer clocks through glbl.GSR. Inputs launch at +2 ns. Observe outputs at -2 ns.
        #168000;
        $display("CLOCK period_ps=%0d start_ps=%0t",PERIOD,$time);
        forever #(PERIOD/2) clk=~clk;
    end
    always @(negedge clk) begin
        #(PERIOD/2-IO);
        check_en=en; check_wr=wr; check_addr=addr; check_wd=wd; check_busy=busy; check_done=done;
    end
    always @(posedge busy) if(track)
        $display("BUSY_RISE %0d %0t %0t",seqno,$time,$time-t_edge);
    always @(posedge done) if(track)
        $display("DONE_RISE %0d %0t %0t",seqno,$time,$time-t_edge);
    always @(posedge clk) begin
        t_edge=$time;
        if(track) begin
            if ({busy,done,en,wr} !== {check_busy,check_done,check_en,check_wr} ||
                (|en && (addr!==check_addr || (wr && wd!==check_wd))))
                $display("BOUNDARY_CHANGE %0d %0t",seqno,$time);
            if ((^{busy,done,en,wr}) === 1'bx) $fatal(1,"unknown control at edge %0t",$time);
            if (!active && (en!==0 || wr!==0))
                $fatal(1,"unframed access %0t reset=%b wr=%b en=%h",$time,rst_n,wr,en);
            if (active) begin
                if(start) cyc=1; else cyc=cyc+1;
                if (|en) begin
                    $fdisplay(busf,"%0d %0d %0d %b %h %022h %032h",seqno,id,cyc,wr,en,addr,wr?wd:rd);
                    if(en!==8'hff || (^addr)===1'bx) $fatal(1,"bad address or enable");
                    if(wr) begin w=w+1; last=cyc; end
                    else case(addr[10:9])
                        0:q=q+1;
                        1:k=k+1;
                        2:v=v+1;
                        default:$fatal(1,"bad read");
                    endcase
                    for (i=0;i<8;i=i+1) begin
                        a=addr[11*i+:11];
                        if (seen[a] || (a>=1536)!=wr) $fatal(1,"duplicate or out of bounds %0d",a);
                        seen[a]=1;
                        if(wr && a!=1536+8*(w-1)+i) $fatal(1,"write groups out of order");
                        if(wr && a!=addr[10:0]+i) $fatal(1,"unordered write lanes");
                        if(!wr && ((a/512)!=(addr[10:0]/512) || (^rd[16*i+:16])===1'bx))
                            $fatal(1,"bad read lane");
                    end
                end
            end
        end
    end
    initial begin
        plan=$fopen("plan.txt","r"); inf=$fopen("input.mem","r");
        outf=$fopen("output.mem","w"); busf=$fopen("bus.txt","w");
        if (!plan || !inf || !outf || !busf || $fscanf(plan,"%d",n)!=1 || n!=8) $fatal(1,"files");
        complete=0; aborted=0;
        repeat(22) @(posedge clk);
        #IO; track=1; rst_n=1;
        repeat(4) @(posedge clk);
        #IO;
        for(seqno=0;seqno<n;seqno=seqno+1) begin
            if ($fscanf(plan,"%d %d",id,cut)!=2) $fatal(1,"plan");
            if (busy!==0 || done!==0 || en!==0) $fatal(1,"unclean idle");
            // Deliberately keep previous O words. Every new frame must overwrite all of them.
            for(j=0;j<1536;j=j+1) begin
                if($fscanf(inf,"%h",val)!=1) $fatal(1,"input");
                ram.mem[j]=val;
            end
            @(posedge clk); #IO;
            q=0; k=0; v=0; w=0; last=0; seen=0; cyc=0;
            active=1; start=1;
            $display("START %0d %0d %0d %0t",seqno,id,cut,$time);
            @(posedge clk); #IO; start=0;
            if(cut>0) begin
                repeat(cut-1) @(posedge clk);
                #IO;
                if(cyc!=cut || busy!==1 || done!==0) $fatal(1,"abort outside frame");
                $display("ABORT %0d %0d %0d %0d %0d %0d %0d %0t",seqno,id,cyc,q,k,v,w,$time);
                rst_n=0; active=0; aborted=aborted+1;
                repeat(8) begin
                    @(posedge clk); #(PERIOD-IO);
                    if (busy!==0 || done!==0 || wr!==0 || en!==0) $fatal(1,"quiescence");
                end
                @(posedge clk); #IO; rst_n=1;
                repeat(4) @(posedge clk);
                #IO;
            end else begin
                #(PERIOD-2*IO);
                while(cyc<350) begin
                    if(busy!==1 || done!==0) $fatal(1,"early stop %0d %0d",id,cyc);
                    @(posedge clk); #(PERIOD-IO);
                end
                if (busy!==0 || done!==1 || cyc!=350 || last!=350 || seen!=={2048{1'b1}} ||
                    q!=64 || k!=64 || v!=64 || w!=64)
                    $fatal(1,"completion id=%0d cyc=%0d q=%0d k=%0d v=%0d w=%0d last=%0d busy=%b done=%b",
                        id,cyc,q,k,v,w,last,busy,done);
                for(j=1536;j<2048;j=j+1) $fdisplay(outf,"%04h",ram.mem[j]);
                $display("RESULT %0d %0d %0d %0d %0d %0d %0d %0d %0t",seqno,id,cyc,q,k,v,w,last,$time);
                complete=complete+1; active=0;
                @(posedge clk); #(PERIOD-IO);
                if(busy!==0 || done!==0 || en!==0) $fatal(1,"done width");
            end
        end
        $fclose(plan); $fclose(inf); $fclose(outf); $fclose(busf);
        $display("FINISHED completed=%0d aborted=%0d",complete,aborted);
        $finish;
    end
endmodule
