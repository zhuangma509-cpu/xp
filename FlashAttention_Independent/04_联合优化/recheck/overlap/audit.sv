`timescale 1ns/1ps
// Independent, edge-scripted host. Stimuli and expected control are generated
// in Python; packet addresses and registered responses are checked here.
// No access to the contents of a bank, no force/deposit.
module audit #(parameter integer NS=12, CYCLES=323, SPLIT=0);
    reg clk=0, rst_n=0, start=0, host_en=0, host_we=0;
    reg [10:0] host_addr=0;
    reg [15:0] host_wdata=0;
    wire busy,done,host_ready;
    wire [15:0] host_rdata;
    fa_sram_top shell(.*);
    always #(NS/2) clk=!clk;
    wire [7:0] bank_we;
    wire [63:0] bank_wraddr,bank_rdaddr;
    wire [127:0] bank_d;
    for(genvar g=0;g<8;g=g+1) begin: tap
        assign bank_we[g]=shell.banks[g].bank_u.we;
        assign bank_wraddr[8*g+:8]=shell.banks[g].bank_u.index;
        assign bank_rdaddr[8*g+:8]=shell.banks[g].bank_u.host_index;
        assign bank_d[16*g+:16]=shell.banks[g].bank_u.d;
    end
    reg [127:0] script[0:2047];
    reg [15:0] data[0:2047];
    reg [15:0] status, addr, wd, expected, id, c, pkt, episode;
    integer df,sf,tf,of,bytes,n,tick=0,nr=0,nw=0,hw=0,hr=0,both=0,alias_checks=0;
    integer k,a,b,m,word,r,slot,idx;
    reg [7:0] we,ena;
    reg [18:0] before_edge;
    reg [127:0] response;
    reg read_beat,write_beat,delayed=0,accepted_read,accepted_write;
    function automatic integer wanted(input integer cycle, lane);
        integer off,tile,col,phase,seg;
        begin
            off=cycle-2;
            if(off<128) begin
                seg=SPLIT!=0 ? 16 : 32;
                phase=(off/seg)%4;
                case(phase)
                    0:tile=0; 1:tile=512; 2:tile=768; default:tile=256;
                endcase
                col=off%seg+(off/(4*seg))*seg;
                wanted=tile+32*lane+col;
            end else if(SPLIT!=0)
                wanted=1024+((off/8)%2)*256+32*(off%8)+8*((off-128)/16)+lane;
            else if(off<160) wanted=1024+8*(off-128)+lane;
            else wanted=1280+32*(off%8)+8*((off-160)/8)+lane;
        end
    endfunction
    initial begin
        sf=$fopen("script.bin","rb");
        df=$fopen("vectors.bin","rb");
        tf=$fopen("events.log","w");
        of=$fopen("host.hex","w");
        if(!sf||!df||!tf||!of) $fatal(1,"open");
        repeat(3) @(posedge clk); #2;
        bytes=$fread(script,sf);
        while(bytes>0) begin
            if((bytes%16)!=0) $fatal(1,"script");
            for(n=0;n<bytes/16;n=n+1) begin
                tick=tick+1;
                {status,addr,wd,expected,id,c,pkt,episode}=script[n];
                {host_we,host_en,start,rst_n}=status[3:0];
                host_addr=addr[10:0];
                host_wdata=wd;
                if(c==1) begin
                    if($fseek(df,4096*id,0)!=0) $fatal(1,"seek id=%0d",id);
                    if($fread(data,df)!=4096) $fatal(1,"fread id=%0d",id);
                end
                if($time%NS!=NS/2+2) $fatal(1,"launch");
                #(NS-4);
                before_edge={busy,done,host_ready,host_rdata};
                if($time%NS!=NS/2-2 || before_edge!=={status[5],status[6],status[4],expected})
                    $fatal(1,"pre t=%0d id=%0d c=%0d addr=%0d flags=%h got=%h expected=%h",tick,id,c,addr,status,before_edge,{status[5],status[6],status[4],expected});
                @(posedge clk);
                if($time%NS!=NS/2 || before_edge!=={busy,done,host_ready,host_rdata})
                    $fatal(1,"unstable t=%0d",tick);
                if(shell.conflict!==status[10]) $fatal(1,"conflict t=%0d",tick);
                accepted_write=host_en && host_we && host_ready;
                accepted_read=host_en && !host_we && host_ready;
                read_beat=c>=2 && c<=193;
                write_beat=pkt>0;
                ena={8{read_beat||write_beat}};
                if({shell.en,shell.wr}!=={ena,write_beat}) $fatal(1,"SRAM op t=%0d c=%0d got=%b %h",tick,c,shell.wr,shell.en);
                if(delayed && shell.dut.response!==response) $fatal(1,"registered data changed c=%0d",c);
                if(read_beat || write_beat) begin
                    for(k=0;k<8;k=k+1) begin
                        a=read_beat?wanted(c,k):1536+8*(pkt-1)+k;
                        if(shell.addr[11*k+:11]!==a[10:0])
                            $fatal(1,"address t=%0d c=%0d lane=%0d got=%0d want=%0d",tick,c,k,shell.addr[11*k+:11],a);
                        if((write_beat?shell.wd[16*k+:16]:shell.rd[16*k+:16])!==data[a])
                            $fatal(1,"payload t=%0d c=%0d a=%0d got=%h want=%h",tick,c,a,write_beat?shell.wd[16*k+:16]:shell.rd[16*k+:16],data[a]);
                        if(read_beat) response[16*k+:16]=data[a];
                        if(write_beat && (bank_wraddr[8*k+:8]!==a[10:3] || bank_d[16*k+:16]!==data[a]))
                            $fatal(1,"O bank mismatch t=%0d c=%0d",tick,c);
                    end
                    nr=nr+read_beat; nw=nw+write_beat;
                end
                we={8{write_beat}};
                if(accepted_write) begin
                    if(busy || start || addr>=1536 || !rst_n) $fatal(1,"ungranted host write");
                    b=addr[10]?addr%8:(addr/32)%8;
                    idx=addr[10]?addr/8:32*(addr/256)+addr%32;
                    we[b]=1;
                    if(bank_wraddr[8*b+:8]!==idx[7:0] || bank_d[16*b+:16]!==host_wdata)
                        $fatal(1,"QKV bank mismatch t=%0d a=%0d",tick,addr);
                    hw=hw+1;
                end
                if(bank_we!==we) $fatal(1,"bank enables t=%0d",tick);
                if(accepted_read) begin
                    b=addr%8;
                    if(addr<1536 || !rst_n || bank_rdaddr[8*b+:8]!==addr[10:3]) $fatal(1,"host address");
                    if(bank_we[b] && bank_wraddr[8*b+:8]===bank_rdaddr[8*b+:8])
                        $fatal(1,"same address t=%0d c=%0d",tick,c);
                    hr=hr+1;
                    if(write_beat) alias_checks=alias_checks+1;
                    if(read_beat) both=both+1;
                    $fdisplay(of,"%04h",host_rdata);
                end
                if(status[11])
                    $fdisplay(tf,"%0d %0d %0d %0d %h %h %h %h %b %h %h %h",episode,tick,id,c,status,host_addr,host_wdata,host_rdata,shell.wr,shell.en,shell.addr,shell.wr?shell.wd:shell.rd);
                delayed=read_beat;
                #2;
                if({busy,done,shell.fault}!=={status[7],status[8],status[9]})
                    $fatal(1,"post t=%0d id=%0d c=%0d got=%b expected=%b",tick,id,c,{busy,done,shell.fault},{status[7],status[8],status[9]});
                if(delayed && shell.dut.response!==response) $fatal(1,"registered data c=%0d",c);
                if(done && (!write_beat || pkt!=64 || c!=CYCLES)) $fatal(1,"early done");
            end
            bytes=$fread(script,sf);
        end
        $fclose(sf); $fclose(df); $fclose(tf); $fclose(of);
        $display("PASS ticks=%0d writes=%0d reads=%0d rd8=%0d wr8=%0d host_with_core_read=%0d host_with_core_write=%0d",tick,hw,hr,nr,nw,both,alias_checks);
        $finish;
    end
endmodule
