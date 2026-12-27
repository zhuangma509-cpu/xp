`timescale 1ns/1ps
`define T tb_flash_attention
`define U tb_flash_attention.dut
`define C tb_flash_attention.dut.core
// Passive post-check of actual dataflow. One transfer row per accepted edge.
module timing;
    integer c=0,i,j,pe,pt,fp;
    integer clocked=0,first_p=0,last_p=0;
    integer b;
    initial begin
        fp=$fopen("trace.csv","w");
        $fdisplay(fp,"c,read,issue,qk,pv,vports,qf,kf,mac,raw_qk,raw_pv,cap,fetch,alpha,consume,sm,offer,store,bypass,retire,focc,socc");
    end
`ifdef SPLIT
    wire offered=`U.offer;
    wire last_fetch=`C.sm.high;
`else
    wire offered=`U.wr;
    wire last_fetch=`C.sm.pair_id==3;
`endif
    always @(posedge `T.clk) if(`T.rst_n && (`U.accept || `T.busy)) begin
        c=c+1;
        pe=0;
        for(i=0;i<8;i=i+1) for(j=0;j<8;j=j+1)
            pe=pe+`C.array.valid_q[i+j];
        clocked=clocked+pe;
        pt=-1;
        if(`C.sv) pt={`C.sq,`C.sk,`C.sr};
        $fdisplay(fp,"%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
         c,`C.read,`C.issue,`C.issue && !`C.pv,`C.issue && `C.pv,
         `C.issue && `C.pv ? (`C.split ? 2 : 1) : 0,
         `C.issue && `C.hit_q,`C.issue && `C.hit_k,
         pe,`C.pop && !`C.tag[4],`C.pop && `C.tag[4],
         `C.cap,`C.sm.fetch,`C.sm.fetch && `C.sm.insert_a,
         `C.sm.fetch && !`C.sm.insert_a && last_fetch,
         pt,offered,`U.store,`U.bypass,`U.retire,$countones(`C.fvalid),$countones(`C.svalid));
        if(`U.finish) begin
            $fclose(fp);
            if(clocked!==16384) $fatal(1,"MAC total %d",clocked);
            $display("PE total=%0d",clocked);
        end
    end
endmodule
