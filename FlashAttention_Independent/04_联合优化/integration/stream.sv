`timescale 1ns/1ps
// Each frame has one host word per available cycle. Count edges without idle gaps.
module stream #(parameter integer CYCLES=323);
reg clk=0,rst_n=0,start=0,host_en=0,host_we=0;
reg [10:0] host_addr=0;
reg [15:0] host_wdata=0;
wire busy,done,host_ready;
wire [15:0] host_rdata;
fa_sram_top shell(.*);
always #7 clk=!clk;
integer tick=0,frame,fd,id,i,load_tick,prev_tick,compute_tick;
always @(posedge clk) tick<=tick+1;
reg [15:0] data [0:2047];
initial begin
    fd=$fopen("stream.bin","rb");
    if(!fd) $fatal(1,"open");
    repeat(3) @(negedge clk); rst_n=1;
    for(frame=0;frame<5;frame=frame+1) begin
        if($fread(data,fd)!=4096) $fatal(1,"frame=%d read",frame);
        host_en=1;host_we=1;load_tick=tick+1;
        for(i=0;i<1536;i=i+1) begin
            host_addr=i;host_wdata=data[i];
            @(posedge clk);
            if({busy,done,host_ready}!==3'b001) $fatal(1,"frame=%d load=%d",frame,i);
            @(negedge clk);
        end
        host_en=0;host_we=0;start=1;compute_tick=tick+1;
        if(frame && compute_tick-prev_tick!=2048+CYCLES) $fatal(1,"frame=%d II",frame);
        prev_tick=compute_tick;
        for(i=1;i<=CYCLES;i=i+1) begin
            @(posedge clk);
            if(host_ready!==0) $fatal(1,"frame=%d c=%d ready",frame,i);
            #1;
            if({busy,done}!==((i==CYCLES)?2'b01:2'b10)) $fatal(1,"frame=%d c=%d done",frame,i);
            @(negedge clk); start=0;
        end
        host_en=1;
        for(i=1536;i<2048;i=i+1) begin
            host_addr=i;@(posedge clk);
            if({busy,done,host_ready}!=={1'b0,(i==1536),1'b1} || host_rdata!==data[i])
                $fatal(1,"frame=%d read=%d got=%h expected=%h",frame,i,host_rdata,data[i]);
            @(negedge clk);
        end
        if(tick-load_tick+1!=2048+CYCLES) $fatal(1,"latency");
        $display("FRAME %0d %0d %0d %0d %0d",frame,load_tick,compute_tick,tick,tick-load_tick+1);
    end
    $display("PASS 5 frames interval=%0d cycles",2048+CYCLES);
    $finish;
end
endmodule
