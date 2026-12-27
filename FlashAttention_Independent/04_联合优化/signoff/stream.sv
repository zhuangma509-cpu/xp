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
// One rising edge launches each request with +2 ns input delay.
// Observe the data and controls at -2 ns and at the receiving rising edge.
integer checks=0;
task automatic sample(input [2:0] status, input bit reading);
  reg [18:0] pre;
  begin
    if($time%14!=9) $fatal(1,"launch phase");
    #10;
    pre={busy,done,host_ready,host_rdata};
    if($time%14!=5 || pre[18:16]!==status || (reading && host_rdata!==data[i]))
        $fatal(1,"frame=%d i=%d before edge got=%h want=%h",frame,i,host_rdata,data[i]);
    @(posedge clk);
    if($time%14!=7 || pre!=={busy,done,host_ready,host_rdata})
        $fatal(1,"frame=%d i=%d capture changed",frame,i);
    checks=checks+1;
    #2;
  end
endtask
initial begin
    fd=$fopen("stream.bin","rb");
    if(!fd) $fatal(1,"open");
    repeat(3) @(posedge clk); #2; rst_n=1;
    for(frame=0;frame<5;frame=frame+1) begin
        if($fread(data,fd)!=4096) $fatal(1,"frame=%d read",frame);
        host_en=1;host_we=1;load_tick=tick+1;
        for(i=0;i<1536;i=i+1) begin
            host_addr=i;host_wdata=data[i];
            sample(3'b001,0);
        end
        host_en=0;host_we=0;start=1;compute_tick=tick+1;
        if(frame && compute_tick-prev_tick!=2048+CYCLES) $fatal(1,"frame=%d II",frame);
        prev_tick=compute_tick;
        for(i=1;i<=CYCLES;i=i+1) begin
            sample({(i!=1),2'b00},0);
            start=0;
        end
        host_en=1;
        for(i=1536;i<2048;i=i+1) begin
            host_addr=i;
            sample({1'b0,(i==1536),1'b1},1);
        end
        if(tick-load_tick+1!=2048+CYCLES) $fatal(1,"latency");
        $display("FRAME %0d %0d %0d %0d %0d",frame,load_tick,compute_tick,tick,tick-load_tick+1);
    end
    if(checks!=5*(2048+CYCLES)) $fatal(1,"coverage");
    $display("RISING launch=+2ns read=-2ns/edge edges=%0d output_words=2560",checks);
    $display("PASS 5 frames interval=%0d cycles",2048+CYCLES);
    $finish;
end
endmodule
