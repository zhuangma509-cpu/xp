`timescale 1ns/1ps
module timeline;
    reg clk=0,rst_n=0,start=0;
    wire busy,done,wr;
    wire [7:0] en;
    wire [87:0] addr;
    wire [127:0] rd,wd;
    flash_attention_top
`ifdef EXPLICIT_ONE
      #(.EXP_MODE(1))
`endif
      dut(clk,rst_n,start,busy,done,11'd0,11'd512,11'd1024,11'd1536,wr,en,addr,wd,rd);
    simple_sram_8port #(.ADDR_W(11),.DATA_W(16),.DEPTH(2048)) ram(clk,wr,en,addr,wd,rd);
    always #5 clk=~clk;
`define E dut.core
    integer f,c;
    initial begin
        f=$fopen("../../rtl/dev_input/qkv.u16be","rb"); if($fread(ram.mem,f,0,1536)!=3072)$fatal(1,"load");
        @(negedge clk);rst_n=1;start=1;
        for(c=1;c<=355;c=c+1)begin
          @(posedge clk);
          $display("%0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",c,`E.issue,`E.ready,`E.array.fire,`E.array.launch,`E.array.finish,`E.array.push,`E.pop,`E.cap,`E.sv,`E.pvalid,`E.take,wr,`E.rv,`E.h);
          @(negedge clk); start=0;
          if(done)$finish;
        end
        $fatal(1,"timeout");
    end
endmodule
