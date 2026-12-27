`timescale 1ns/1ps
// A passive Icarus root for the unmodified teacher testbench. No core internals,
// fixed cycle count, prescribed read schedule or assumption of eight active lanes.
`define T tb_flash_attention
module course_watch;
`ifdef FA_EXP_MODE
    defparam tb_flash_attention.dut.EXP_MODE = `FA_EXP_MODE;
    initial if (`T.dut.EXP_MODE !== `FA_EXP_MODE) $fatal(1,"EXP_MODE");
`endif
    integer cycles=0, nr=0, nw=0, reads=0, writes=0, first=0, last=0;
    integer p, addr;
    reg active=0, ended=0;
    always @(posedge `T.clk) begin
        if (`T.rst_n) begin
            if (`T.start) begin
                if (active || ended || `T.tb_owns_sram) $fatal(1, "start");
                active=1;
            end
            if ((^`T.dut_en) === 1'bx) $fatal(1, "unknown enable");
            if (!active || `T.tb_owns_sram) begin
                if (`T.dut_en !== 0) $fatal(1,"unframed access");
            end else begin
                cycles=cycles+1;
                if (|`T.dut_en) begin
                    if (`T.dut_wr_mode === 1'b1) begin
                        nw=nw+1;
                        if (first==0) first=cycles;
                        last=cycles;
                    end else if (`T.dut_wr_mode === 1'b0) nr=nr+1;
                    else $fatal(1,"direction");
                    for (p=0;p<8;p=p+1) if (`T.dut_en[p]) begin
                        addr=`T.dut_addr[p*11+:11];
                        if ((^addr) === 1'bx) $fatal(1,"address X/Z");
                        if (`T.dut_wr_mode) begin
                            if (writes>=512 || addr!=1536+writes)
                                $fatal(1,"write order cycle=%0d lane=%0d want=%0d got=%0d", cycles,p,1536+writes,addr);
                            if (`T.dut_wdata[p*16+:16] !== `T.expected[writes])
                                $fatal(1,"payload cycle=%0d word=%0d",cycles,writes);
                            writes=writes+1;
                        end else begin
                            if (addr>=1536 || `T.sram_rdata[p*16+:16] !== `T.stimulus[addr])
                                $fatal(1,"read outside QKV or data mismatch");
                            reads=reads+1;
                        end
                    end
                end
            end
            #1;
            if (active) begin
                if ({`T.busy,`T.done}===2'b01) begin
                    if (writes!=512) $fatal(1,"early done");
                    active=0; ended=1;
                    $display("COURSE cycles=%0d first=%0d last=%0d read_beats=%0d write_beats=%0d read_words=%0d write_words=%0d order=strict",cycles,first,last,nr,nw,reads,writes);
                end else if ({`T.busy,`T.done}!==2'b10) $fatal(1,"busy/done");
            end else if ({`T.busy,`T.done}!==2'b00) $fatal(1,"idle or done width");
        end
    end
endmodule
`undef T
