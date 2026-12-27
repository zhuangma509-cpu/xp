`timescale 1ns/1ps
// Passive roots only. The teacher testbench, DUT, and protocol watcher are untouched.
`define C tb_flash_attention.dut.core
`define S tb_flash_attention.dut.core.sm
module internal_monitor;
    integer fd,cycle=0;
`ifdef ECO
    localparam FINAL=9;
    wire [127:0] alt=`C.split ? `C.rhs_odd : 128'd0;
    wire [20:0] d_read=`C.denom[`C.r];
`else
    localparam FINAL=17;
    wire [127:0] alt=0;
    wire [20:0] d_read=`C.denom[`C.h[5]][`C.h[2:0]*21+:21];
`endif
`ifdef COMPACT
    wire [191:0] compact=`C.compact;
    wire [95:0] b0,b1;
    for(genvar j=0;j<4;j=j+1) begin
        assign b0[24*j+:24]=`C.math[j].u0;
        assign b1[24*j+:24]=`C.math[j].u1;
    end
`else
    wire [191:0] compact=0;
    wire [95:0] b0=0,b1=0;
`endif
    initial begin
        fd=$fopen("events.log","w");
        if(!fd) $fatal(1,"no event log");
    end
    always @(posedge tb_flash_attention.clk) begin
        if(tb_flash_attention.rst_n && (tb_flash_attention.start || tb_flash_attention.busy)) cycle=cycle+1;
        if(`C.run) begin
            if (`C.issue && `C.ready)
                $fdisplay(fd,"I %0d %h %h %h %h %h",cycle,{`C.pv,`C.group_id,`C.key_id,`C.slice_id},`C.beat,`C.lhs,`C.rhs,alt);
            if(`C.cap)
                $fdisplay(fd,"Q %0d %h %h",cycle,{`C.tag[3:2],`C.row},`C.result);
            if(`S.live[1])
                $fdisplay(fd,"E %0d %h %h",cycle,`S.meta[1],`S.dif);
            if(`S.live[5])
                $fdisplay(fd,"F %0d %h %h",cycle,`S.meta[5],`S.result);
            if(`C.sv)
                $fdisplay(fd,"S %0d %h %h %h %h %h %h %h",cycle,{`C.sq,`C.sk,`C.sr},`C.p,`C.sum,`C.a,`C.sk ? `C.dval : 21'd0,`C.m0,`C.mf);
`ifdef ECO
            if(`C.d_pending)
                $fdisplay(fd,"D %0d %h %h %h %h",cycle,`C.dtag,`C.dprod,`C.dnew,`C.dcommit);
`endif
            if(`C.pop && `C.tag[4])
                $fdisplay(fd,"P %0d %h %h %h",cycle,{`C.tag[3:0],`C.row},`C.result,compact);
            if(`C.take)
                $fdisplay(fd,"T %0d %h %h %h %h %h",cycle,{`C.h,`C.part},b0,b1,`C.alpha[`C.r],d_read);
            if(`C.live[1])
                $fdisplay(fd,"M %0d %h %h %h",cycle,`C.ids[1],`C.merged,`C.d2);
            if(`C.live[FINAL])
                $fdisplay(fd,"N %0d %h %h",cycle,`C.ids[FINAL],`C.norm);
        end
    end
endmodule
