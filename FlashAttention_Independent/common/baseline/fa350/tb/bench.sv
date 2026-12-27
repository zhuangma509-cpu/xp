`timescale 1ns/1ps
// Enhanced fixed-read BASE2 test. Abort timing is relative to start acceptance.
// Each plan line contains decimal id qbase kbase vbase obase cut phase flags.
// flags[0] mutates input bases after acceptance, flags[1] pulses start while
// busy, flags[2] snapshots/replaces memory at a negedge for adjacent starts.
module bench;
    localparam integer TARGET=350;
    reg clk=0,rst_n=0,start=0,host=1,host_wr=0;
    reg [10:0] qi,ki,vi,oi;
    reg [7:0] host_en=0;
    reg [87:0] host_a=0;
    reg [127:0] host_d=0;
    wire busy,done,wr;
    wire [7:0] en;
    wire [87:0] addr;
    wire [127:0] wd,rd;
    flash_attention_top #(.EXP_MODE(1)) dut(.clk(clk),.rst_n(rst_n),.start(start),.busy(busy),.done(done),
        .q_base_addr(qi),.k_base_addr(ki),.v_base_addr(vi),.out_base_addr(oi),
        .sram_wr_mode(wr),.sram_en(en),.sram_addr(addr),.sram_wdata(wd),.sram_rdata(rd));
    simple_sram_8port #(.ADDR_W(11),.DATA_W(16),.DEPTH(2048)) ram(
        .clk(clk),.wr_mode(host ? host_wr : wr),.en(host ? host_en : en),
        .addr(host ? host_a : addr),.wdata(host ? host_d : wd),.rdata(rd));

    always #5 clk=~clk;
    reg [15:0] stim[0:1535],expword[0:511];
    reg [511:0] seen[0:3];
    integer pf,xf,yf,of,bf,total,entry,id,q,k,v,o,cut,phase,flags;
    integer cyc,nq,nk,nv,nw,first,last,physical,accept_tick,stale,aborted,completed;
    integer tick=0;
    string pname,xname,yname;
    always @(posedge clk) begin
        tick <= tick+1;
        if(host && rst_n && {en,wr}!==9'd0)
            $fatal(1,"id %0d unexpected DUT bus access during host transfer",id);
        if(host) begin
            #1;
            if({busy,done,en,wr}!==11'd0) $fatal(1,"id %0d non-idle under host",id);
        end
    end

    function automatic integer write_time(input integer n);
        if(n<4) write_time=210+16*n;
        else if(n<=32) write_time=255+n;
        else if(n<36) write_time=290+16*(n-33);
        else write_time=287+n;
    endfunction
    function automatic integer read_block(input integer n);
        // Q0,Q1,K0,K1,V0,V1 encoded as 0..5
            case(n/32)
                0:read_block=0;1:read_block=2;2:read_block=3;
                3:read_block=1;4:read_block=4;5:read_block=5;
                default:read_block=-1;
            endcase
    endfunction

    task automatic load_frame;
        integer i,j,base;
        begin
            if ($fseek(xf,7680*entry,0)!=0 || $fseek(yf,2560*entry,0)!=0) $fatal(1,"seek");
            for(i=0;i<1536;i=i+1)
                if($fscanf(xf,"%h",stim[i])!=1 || (^stim[i])===1'bx) $fatal(1,"id %0d bad input %0d",id,i);
            for(i=0;i<512;i=i+1)
                if($fscanf(yf,"%h",expword[i])!=1 || (^expword[i])===1'bx) $fatal(1,"id %0d bad expectation %0d",id,i);
            if(q%512 || k%512 || v%512 || o%512 || q<0 || k<0 || v<0 || o<0 ||
               q>1536 || k>1536 || v>1536 || o>1536 ||
               q==k || q==v || q==o || k==v || k==o || v==o)
                $fatal(1,"invalid map");
            host=1;
            for(i=0;i<1536;i=i+8) begin
                base=i<512?q:(i<1024?k:v);
                if(flags[2]) begin
                    for(j=0;j<8;j=j+1) ram.mem[base+i%512+j]=stim[i+j];
                end else begin
                    host_en='1; host_wr=1;
                    for(j=0;j<8;j=j+1) begin
                        host_a[11*j+:11]=base+i%512+j;
                        host_d[16*j+:16]=stim[i+j];
                    end
                    @(negedge clk);
                end
            end
            host_en=0; host_wr=0; host=0;
        end
    endtask

    task automatic check_bus(input integer reset_edge);
        integer r,lane,m,a,off,base,want,blockno,step;
        reg [15:0] value;
        begin
            r=nq+nk+nv;
            if((^en)===1'bx || (^wr)===1'bx || (en!='1 && en!=0) || (wr && en!='1))
                $fatal(1,"id %0d c %0d illegal en=%h wr=%b",id,cyc,en,wr);
            if(reset_edge!=0 && {en,wr}!==9'd0) $fatal(1,"access during reset");
            if(reset_edge==0) begin
                if((nw<64 && cyc==write_time(nw)) != wr ||
                   (r<192 && cyc==2+r) != (!wr && en=='1))
                    $fatal(1,"id %0d c %0d unexpected access r=%0d nw=%0d wr=%b en=%h",id,cyc,r,nw,wr,en);
            end
            if (en=='1) begin
                $fdisplay(bf,"%0d %0d %0d %b %022h %032h",entry,cyc,reset_edge,wr,addr,wr?wd:rd);
                if((^addr)===1'bx || (^(wr?wd:rd))===1'bx)
                    $fatal(1,"id %0d c %0d X/Z in active transfer",id,cyc);
                if(wr) begin
                    if(nw>=64) $fatal(1,"extra write");
                    m=3; base=o;
                    off=nw*8;
                    step=1;
                end else begin
                    blockno=read_block(r);
                    if(blockno<0) $fatal(1,"extra read");
                    m=blockno/2; base=m==0?q:(m==1?k:v); step=m==2?1:32;
                    off=(blockno%2)*256+(r%32)*(m==2?8:1);
                    if(m==2 && r>=160) off=256+32*(r%8)+8*((r-160)/8);
                end
                for(lane=0;lane<8;lane=lane+1) begin
                    a=addr[11*lane+:11];
                    want=off+step*lane;
                    value=wr?wd[16*lane+:16]:rd[16*lane+:16];
                    if(want<0 || want>=512 || a!=base+want)
                        $fatal(1,"id %0d c %0d lane %0d m %0d addr %0d want %0d",id,cyc,lane,m,a,base+want);
                    if(wr) begin
                        if(seen[3][want]) $fatal(1,"duplicate write %0d",want);
                        if(value!==expword[want]) $fatal(1,"id %0d c %0d O[%0d]=%h expected %h",id,cyc,want,value,expword[want]);
                    end else begin
                        if(seen[m][want]) $fatal(1,"duplicate read m=%0d off=%0d",m,want);
                        if(value!==stim[512*m+want]) $fatal(1,"id %0d c %0d bad read m=%0d off=%0d",id,cyc,m,want);
                    end
                    seen[m][want]=1'b1;
                end
                if(reset_edge!=0) begin
                    $display("RESET_ACCESS %0d %0d %0d %b %022h %032h",entry,id,cyc,wr,addr,wr?wd:rd);
                    stale=stale+1;
                end else case(m)
                    0:nq=nq+1;
                    1:nk=nk+1;
                    2:nv=nv+1;
                    3:begin
                        if(nw==0) first=cyc;
                        last=cyc; nw=nw+1;
                    end
                endcase
            end
        end
    endtask

    task automatic read_result;
        integer i,j;
        reg [15:0] got;
        begin
            if(nq!=64 || nk!=64 || nw!=64 || nv!=64 ||
               seen[0]!=='1 || seen[1]!=='1 ||
               seen[2]!=='1 || seen[3]!=='1 ||
               cyc!=last || first!=210) $fatal(1,"id %0d incomplete coverage",id);
            host=1;
            for(i=0;i<512;i=i+8) begin
                if(!flags[2]) begin
                    host_en='1;
                    for(j=0;j<8;j=j+1) host_a[j*11+:11]=o+i+j;
                    #1;
                end
                for(j=0;j<8;j=j+1) begin
                    got=flags[2]?ram.mem[o+i+j]:rd[16*j+:16];
                    $fdisplay(of,"%04h",got);
                    if(got!==expword[i+j]) $fatal(1,"id %0d readback O[%0d] expected %h got %h",id,i+j,expword[i+j],got);
                end
                if(!flags[2]) @(negedge clk);
            end
            host_en=0;
            completed=completed+1;
        end
    endtask

    task automatic abort_frame;
        integer i;
        begin
            // Enter at falling edge after cut, with DUT still driving SRAM.
            if(phase==1) #3;
            rst_n=0;
            for(i=0;i<(phase==0?1:3);i=i+1) begin
                @(posedge clk);
                cyc=cyc+1;
                check_bus(i+1);
                #1;
                if({busy,done,en,wr}!==11'd0) $fatal(1,"id %0d reset failed",id);
                @(negedge clk);
            end
            if(phase==1) #2;
            rst_n=1;
            @(posedge clk);
            if({busy,done,en,wr}!==11'd0) $fatal(1,"bad release");
            #1;
            if({busy,done,en,wr}!==11'd0) $fatal(1,"late transfer");
            @(negedge clk);
            aborted=aborted+1;
            cyc=cut;
        end
    endtask

    task automatic run_frame;
        integer i;
        begin
            load_frame();
            qi=q;ki=k;vi=v;oi=o;
            nq=0; nk=0; nv=0; nw=0; first=0; last=0; stale=0;
            for(i=0;i<4;i=i+1) seen[i]='0;
            start=1; accept_tick=tick+1;
            cyc=0;
            do begin
                @(posedge clk);
                cyc=cyc+1;
                if(cyc>2000) $fatal(1,"id %0d timeout",id);
                if(busy!==(cyc!=1) || (cyc>1 && done!==0)) $fatal(1,"id %0d c %0d bad state before edge",id,cyc);
                check_bus(0);
                #1;
                if({busy,done}!==2'b01 && {busy,done}!==2'b10)
                    $fatal(1,"id %0d c %0d busy %b done %b",id,cyc,busy,done);
                if(done!==(cyc==TARGET)) $fatal(1,"id %0d early or missing done at %0d",id,cyc);
                if(done && ({wr,en}!==9'b0 || cut!=0)) $fatal(1,"bus active at done or abort missed");
                @(negedge clk);
                start=flags[1] && (cyc==1 || cyc==64 || cyc==209 || cyc==336 || cyc==TARGET-1);
                if(flags[0]) begin qi=k;ki=v;vi=o;oi=q; end
            end while(!done && cyc!=cut);
            start=0;
            if(cut!=0) abort_frame();
            else read_result();
            $display("FRAME %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",entry,id,accept_tick,cyc,nq,nk,nv,nw,first,last,cut,stale);
            $fflush();
        end
    endtask

    initial begin
        if(!$value$plusargs("PLAN=%s",pname) || !$value$plusargs("QKV=%s",xname) ||
            !$value$plusargs("EXPECT=%s",yname) || !$value$plusargs("TOTAL=%d",total)) $fatal(1,"args");
        pf=$fopen(pname,"r"); xf=$fopen(xname,"r"); yf=$fopen(yname,"r");
        of=$fopen("actual.mem","w"); bf=$fopen("bus.log","w");
        if(!pf || !xf || !yf || !of || !bf || total<=0) $fatal(1,"files");
        completed=0; aborted=0;
        repeat(4) @(negedge clk);
        rst_n=1;
        for(entry=0;entry<total;entry=entry+1) begin
            if($fscanf(pf,"%d%d%d%d%d%d%d%d",id,q,k,v,o,cut,phase,flags)!=8)
                $fatal(1,"malformed plan row %0d",entry);
            run_frame();
        end
        host=1;
        repeat(4) @(negedge clk);
        $display("END %0d %0d",completed,aborted);
        $fclose(pf);$fclose(xf);$fclose(yf);$fclose(of);$fclose(bf);
        $finish;
    end
endmodule
