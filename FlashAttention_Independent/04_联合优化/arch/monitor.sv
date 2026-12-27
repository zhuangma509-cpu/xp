 // Drop-in passive capture task for the 01 trace harness. External protocol,
 // readback, base permutations, busy starts and abort checks remain unchanged.
`define C dut.core
 task capture;
 begin
   if(`C.run) begin
     $display("M %0d %h %h %h %h %h %h",cy,`C.array.valid_q[14:0],`C.array.reserved,`C.array.filled,`C.fvalid,`C.svalid,dut.valid);
     if(`C.array.fire)
        $display("I %0d %h %h %h %h %h %h %h",cy,`C.array.tag,`C.beat,`C.lhs,`C.rhs,ODD,HITQ,HITK);
     if(`C.pop)
        $display("R %0d %h %h %h %h",cy,`C.tag,`C.row,`C.result,`C.tag[4]?`C.put:0);
     if(`C.sv)
        $display("P %0d %h %h %h %h %h %h %h",cy,`C.sq,`C.sk,`C.sr,`C.p,`C.a,`C.sum,`C.sk?`C.dval:0);
     COEFFICIENT
     if(`C.take)
        $display("T %0d %h %h %h %h",cy,`C.h,`C.part,`C.slot,PVHIT);
     if(`C.live[1])
        $display("U %0d %h %h %h",cy,`C.ids[1],`C.merged,`C.d2);
     if(`C.live[LASTIDX])
        $display("N %0d %h %h",cy,`C.ids[LASTIDX],`C.norm);
     if(`C.wr) $display("A %0d %h %h %h",cy,dut.incoming,dut.wd,dut.bypass);
   end
   if(wr) $display("W %0d %h %h",cy,dut.head,wd);
   #1;
 end
 endtask
`undef C
