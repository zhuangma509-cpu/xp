`timescale 1ps/1ps
// External requests only. Internal signals are passive observations.
module observe;
    reg clk=0, rst_n=0, start=0, host_en=0, host_we=0;
    reg [10:0] host_addr=0;
    reg [15:0] host_wdata=0;
    wire busy,done,host_ready;
    wire [15:0] host_rdata;
    fa_sram_top dut(.*);
    initial begin
        #168000;
        forever #6000 clk=~clk;
    end
    wire [18:0] ext={busy,done,host_ready,host_rdata};
    wire [127:0] payload=dut.wr ? dut.wd : dut.rd;
`ifdef STREAM_VIEW
    wire locked=dut.fault;
`else
    wire locked=0;
`endif
    reg [18:0] x;
    reg [8:0] y;
    reg [87:0] address;
    reg [127:0] data;
    integer f,g,n,i,rc;
    initial begin
        f=$fopen("requests.txt","r");
        g=$fopen("capture.txt","w");
        if(!f || !g || $fscanf(f,"%d",n)!=1 || n<1 || dut.dut.EXP_MODE!=1)
            $fatal(1,"setup");
        repeat (22) @(posedge clk);
        #2000;
        for(i=0;i<n;i=i+1) begin
            rc=$fscanf(f,"%b %b %b %b %h %h",rst_n,start,host_en,host_we,host_addr,host_wdata);
            if(rc!=6 || $time!=428000+12000*i) $fatal(1,"request %d",i);
            #8000;
            x=ext; y={dut.wr,dut.en}; address=dut.addr; data=payload;
            $fwrite(g,"%0d %0t %b%b%b%b %03h %04h %05h %03h %022h %032h ",i,$time,rst_n,start,host_en,host_we,host_addr,host_wdata,x,y,address,data);
            @(posedge clk);
            $fwrite(g,"%0t %05h %03h %022h %032h ",$time,ext,{dut.wr,dut.en},dut.addr,payload);
            if(x!==ext || y!=={dut.wr,dut.en} || ^x===1'bx || ^y===1'bx ||
               ((|dut.en) && (address!==dut.addr || ^address===1'bx || data!==payload || ^data===1'bx)))
                $fatal(1,"early/edge difference or unknown tick=%d",i);
            #1000;
            $fdisplay(g,"%b%b%b",busy,done,locked);
            if(^{busy,done,locked}===1'bx) $fatal(1,"post state %d",i);
            #1000;
        end
        $fclose(f);
        $fclose(g);
        $display("OBSERVED ticks=%0d",n);
        $finish;
    end
endmodule
