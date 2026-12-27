`timescale 1ns/1ps
module smoke;
reg clk=0,rst_n=0,start=0,host_en=0,host_we=0;
reg [10:0] host_addr=0;
reg [15:0] host_wdata=0;
wire busy,done,host_ready;
wire [15:0] host_rdata;
fa_sram_top shell(.*);
always #7 clk=!clk;
integer i,c;
reg [15:0] data [0:2047];
initial begin
    $readmemh("teacher.mem",data);
    repeat(3) @(negedge clk);
    rst_n=1; host_en=1; host_we=1;
    for(i=0;i<1536;i=i+1) begin
        host_addr=i; host_wdata=data[i];
        @(posedge clk); if(host_ready!==1) $fatal(1,"load"); @(negedge clk);
    end
    host_we=0; start=1;
    for(c=1;c<=320;c=c+1) begin
        @(posedge clk); if(host_ready!==0) $fatal(1,"arb");
        #1; if({busy,done} !== ((c==320)?2'b01:2'b10)) $fatal(1,"status %d",c);
        @(negedge clk); start=0;
    end
    for(i=1536;i<2048;i=i+1) begin
        host_addr=i;
        @(posedge clk); if(host_ready!==1 || host_rdata!==data[i]) $fatal(1,"read %d",i);
        @(negedge clk);
    end
    $display("PASS teacher cycles=320 readback=512");
    $finish;
end
endmodule
