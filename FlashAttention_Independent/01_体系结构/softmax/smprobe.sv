// Non-synthesizable probes. Compare the old value seen AT each sampling edge.
`timescale 1ns/1ps
`define C bench.dut.core
`define S bench.dut.core.sm
module smprobe;
    integer fd,steps,c=0;
    initial begin
        fd=$fopen("internal.log","w");
        steps=$fopen("ports.log","w");
        if(!fd || !steps) $fatal(1,"internal probe files");
    end
    always @(posedge bench.clk) begin
        if(!bench.rst_n) c=0;
        else if(bench.dut.accept) c=1;
        else if(bench.busy) begin
            c=c+1;
            if(bench.entry==0) begin
                $fdisplay(steps,"%0d %b %b %0d %b %b %b %b %b %b %b %b %0d %0d",
                    c,`C.array.fire,`C.array.push,`C.returned,`C.pop,`C.sv,
                    `C.take,`C.wr,bench.dut.retire,`C.smgo,`C.array.launch,`C.array.finish,
                    `C.array.reserved,`C.array.filled);
            end
            if(!bench.cut) begin
`ifdef NARROW
                if(`S.live[1])
                    $fdisplay(fd,"E %0d %0d %02h %h",bench.entry,c,`S.meta[1],`S.dif);
                if(`S.live[5])
                    $fdisplay(fd,"F %0d %0d %02h %h",bench.entry,c,`S.meta[5],`S.result);
`else
                if(`S.live[0])
                    $fdisplay(fd,"E %0d %0d %02h %h",bench.entry,c,{`S.meta[0][3],`S.tag_qb,`S.tag_kv,`S.meta[0][2:0],2'b00},`S.dif);
                if(`S.live[4])
                    $fdisplay(fd,"F %0d %0d %02h %h",bench.entry,c,{`S.meta[4][3],`S.tag_qb,`S.tag_kv,`S.meta[4][2:0],2'b00},`S.result);
`endif
                if(`C.sv) $fdisplay(fd,"S %0d %0d %02h %h %h %h %h %h %h",
                    bench.entry,c,{`C.sq,`C.sk,`C.sr},`C.p,`C.a,`C.sum,`C.sk?`C.dval:21'd0,`C.m0,`C.mf);
            end
        end
    end
endmodule
