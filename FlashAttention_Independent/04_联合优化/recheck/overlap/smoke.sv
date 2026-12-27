`timescale 1ns/1ps
// Five real images over a single host lane. No backdoor memory initialization.
module smoke #(parameter integer CYCLES=323, NS=12, STRICT=0, N=5);
    reg clk=0, rst_n=0, start=0, host_en=0, host_we=0;
    reg [10:0] host_addr=0;
    reg [15:0] host_wdata=0;
    wire busy,done,host_ready;
    wire [15:0] host_rdata;
    fa_sram_top shell(.*);
    always #(NS/2) clk=!clk;
    reg [15:0] data[0:N*2048-1];
    integer fd, f, i, c, cyc=0, hrd=0, hwr=0, prev=0, begin_f=0, launch=0;
    localparam II=2048+STRICT, PREFIX=513-CYCLES;
    task automatic step(input reg want_busy, want_done, input integer word);
        reg [18:0] pre;
        reg [15:0] expected;
        begin
            host_en=(word>=0);
            host_addr=host_en?word[10:0]:0;
            host_we=host_en && host_addr<1536;
            host_wdata=host_we?data[word]:0;
            expected=(host_en && !host_we)?data[word]:0;
            if($time%NS!=NS/2+2) $fatal(1,"launch phase");
            #(NS-4);
            pre={busy,done,host_ready,host_rdata};
            if($time%NS!=NS/2-2 || pre!=={want_busy,want_done,host_en,expected})
                $fatal(1,"edge=%0d f=%0d word=%0d c=%0d got=%h want=%h",cyc+1,f,word,c,pre,{want_busy,want_done,host_en,expected});
            @(posedge clk);
            if($time%NS!=NS/2 || pre!=={busy,done,host_ready,host_rdata})
                $fatal(1,"edge=%0d capture",cyc+1);
            if(shell.fault!==0 || shell.conflict!==0) $fatal(1,"edge=%0d deadline",cyc+1);
            if(host_en && !host_we && shell.wr && shell.addr[10:3]===host_addr[10:3])
                $fatal(1,"edge=%0d alias",cyc+1);
            hrd=hrd+(host_en && !host_we); hwr=hwr+host_we;
            cyc=cyc+1;
            #2;
        end
    endtask
    initial begin
        fd=$fopen("stream.bin","rb");
        if(!fd || $fread(data,fd)!=4096*N || $fgetc(fd)!=-1) $fatal(1,"stream.bin");
        $fclose(fd);
        repeat(3) @(posedge clk); #2; rst_n=1;
        for(f=0; f<N; f=f+1) begin
            begin_f=cyc+1;
            for(i=0;i<1536;i=i+1) step(0,0,2048*f+i);
            launch=cyc+1;
            if(f && launch-prev!=II) $fatal(1,"II=%0d",launch-prev);
            prev=launch;
            for(c=1;c<=CYCLES;c=c+1) begin
                start=c==1;
                if(c==CYCLES) step(1,0,STRICT ? -1 : 2048*f+1536);
                else step(c>1,0,f?2048*(f-1)+1536+PREFIX+c-1:-1);
                if({busy,done}!==((c==CYCLES)?2'b01:2'b10))
                    $fatal(1,"f=%0d c=%0d post",f,c);
                start=0;
            end
            $display("FRAME %0d load=%0d start=%0d finish=%0d",f,begin_f,launch,cyc);
            if(f) $display("TAIL %0d edge=%0d",f-1,cyc-1);
            for(i=1-STRICT;i<((f==N-1)?512:PREFIX);i=i+1)
                step(0,i==1-STRICT,2048*f+1536+i);
        end
        $display("TAIL %0d edge=%0d",N-1,cyc);
        if(cyc!=N*II+CYCLES-1 || hrd!=N*512 || hwr!=N*1536) $fatal(1,"coverage");
        $display("PASS frames=%0d II=%0d total=%0d writes=%0d reads=%0d NS=%0d C=%0d STRICT=%0d",N,II,cyc,hwr,hrd,NS,CYCLES,STRICT);
        $finish;
    end
endmodule
