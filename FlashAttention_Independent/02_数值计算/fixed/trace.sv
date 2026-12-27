`timescale 1ns/1ps
// Passive diagnostic. No assignments to DUT, no extra ports in the synthesis tree.
`define CORE bench.dut.core
module trace;
    integer f;
    initial begin
        f=$fopen("internal.log","w");
        if(!f) $fatal(1,"open trace");
    end
    wire [8:0] v0=`CORE.ids[0],v1=`CORE.ids[1];
    wire [3:0] r0={v0[8],v0[5:3]},r1={v1[8],v1[5:3]};
    wire [4:0] c0={v0[7:6],v0[0],2'b0},c1={v1[7:6],v1[0],2'b0};
    wire [3:0] token={`CORE.tag[3],`CORE.row};
    always @(posedge bench.clk) if(`CORE.run) begin
        if(`CORE.cap)
            $fdisplay(f,"S %0d %0d %0d %h",bench.id,token,`CORE.tag[2],`CORE.result);
        if(`CORE.sv) begin
            $fdisplay(f,"P %0d %0d %0d %h %h",bench.id,`CORE.sm_row,`CORE.sk,`CORE.p,`CORE.sum);
            if(`CORE.sk) $fdisplay(f,"A %0d %0d %h %h",bench.id,`CORE.sm_row,`CORE.a,`CORE.dval);
        end
        if(`CORE.pop && `CORE.tag[4] && `CORE.keep)
            $fdisplay(f,"B %0d %0d %0d %0d %h %h",bench.id,token,`CORE.tag[2],`CORE.tag[1:0],`CORE.result,`CORE.compact);
        if(`CORE.live[1] && `CORE.ce)
            $fdisplay(f,"N %0d %0d %0d %h %h",bench.id,r1,c1,`CORE.merged,`CORE.d2);
    end
    for(genvar j=0;j<4;j=j+1) begin: lane
        always @(posedge bench.clk) if(`CORE.run && `CORE.live[0] && `CORE.ce)
            $fdisplay(f,"X %0d %0d %0d %h %h",bench.id,r0,c0+j,
                   `CORE.math[j].history.scaled,`CORE.math[j].history.addend);
    end
endmodule
`undef CORE
