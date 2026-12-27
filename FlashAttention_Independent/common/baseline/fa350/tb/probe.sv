`timescale 1ns/1ps
module probe;
    integer c=0,arrived=0,forwarded=0,stored=0,overlap=0,peak=0;
    integer occupancy=0;
    reg [63:0] seen=0;
    always @(posedge bench.clk) begin
        if(!bench.rst_n) begin
            c=0;
            if({bench.wr,bench.en}!==9'd0) $fatal(1,"reset bus");
        end else if(bench.dut.accept) begin
            c=1;arrived=0;forwarded=0;stored=0;overlap=0;peak=0;occupancy=0;seen=0;
        end else if(bench.busy) begin
            c=c+1;
            if(bench.dut.core_busy!==(c<=336) || bench.dut.core_done!==(c==337)) $fatal(1,"core status c=%0d",c);
            if(bench.dut.wr!==(c>=210 && c<=336 && c%2==0)) $fatal(1,"core cadence");
            if(bench.dut.wr) begin
                if((^bench.dut.incoming)===1'bx || seen[bench.dut.incoming] ||
                    bench.dut.offset>=512 || bench.dut.offset[2:0]!=0)
                    $fatal(1,"duplicate or misaligned result");
                seen[bench.dut.incoming]=1;
                arrived=arrived+1;
                if(bench.dut.valid[bench.dut.incoming]) $fatal(1,"overwrite");
            end
            if(bench.dut.store) begin
                stored=stored+1;
                occupancy=occupancy+1;
                if(bench.dut.retire) begin
                    if(bench.dut.incoming==bench.dut.head) $fatal(1,"same-slot read/write");
                    overlap=overlap+1;
                end
            end
            if(bench.dut.bypass) begin
                forwarded=forwarded+1;
                if(!bench.dut.retire || bench.dut.store) $fatal(1,"bypass not consumed");
            end else if(bench.dut.retire) begin
                if(!bench.dut.valid[bench.dut.head]) $fatal(1,"retire invalid");
                occupancy=occupancy-1;
            end
            if(occupancy>peak) peak=occupancy;
            if(bench.dut.finish) begin
                if(occupancy!=0 || seen!=='1 || arrived!=64 || c!=350) $fatal(1,"incomplete drain");
                $display("BUFFER %0d %0d %0d %0d %0d %0d",bench.entry,arrived,forwarded,stored,overlap,peak);
            end
        end
    end
endmodule
