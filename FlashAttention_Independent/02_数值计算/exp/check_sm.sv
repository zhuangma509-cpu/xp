`timescale 1ns/1ps
module check_sm;
    integer file,idx;
    reg [31:0] seen=0;
    reg [247:0] expected;
    reg [127:0] p;
    reg [15:0] a;
    reg [23:0] sum;
    reg [39:0] m0,m;
    initial begin
        file=$fopen("../rows.bin","rb");
        if(!file) $fatal(1,"rows.bin");
    end
    always @(posedge bench.clk) begin
        if(bench.dut.accept) seen=0;
        else if(bench.busy && bench.dut.core.sv) begin
            idx={bench.dut.core.sq,bench.dut.core.sk,bench.dut.core.sr};
            if((^idx)===1'bx || seen[idx]) $fatal(1,"repeat row id=%0d idx=%0d",bench.id,idx);
            seen[idx]=1;
            if($fseek(file,31*(32*bench.id+idx),0)!=0 || $fread(expected,file)!=31)
                $fatal(1,"missing row id=%0d idx=%0d",bench.id,idx);
            {p,a,sum,m0,m}=expected;
            if({bench.dut.core.p,bench.dut.core.a,bench.dut.core.sum,bench.dut.core.m0,bench.dut.core.mf}
                !== {p,a,sum[18:0],m0[36:0],m[36:0]})
                $fatal(1,"id=%0d idx=%0d P=%h/%h A=%h/%h sum=%h/%h old=%h/%h peak=%h/%h",
                       bench.id,idx,bench.dut.core.p,p,bench.dut.core.a,a,bench.dut.core.sum,sum,
                       bench.dut.core.m0,m0,bench.dut.core.mf,m);
        end
        if(bench.dut.wr && bench.dut.incoming==6'd63) begin
            if(seen!==32'hffffffff ||
                {bench.dut.core.sm.dbg_go_count,bench.dut.core.sm.dbg_exp_batches,
                 bench.dut.core.sm.dbg_alpha_batches,bench.dut.core.sm.dbg_p_batches,
                 bench.dut.core.sm.dbg_valid_batches}!=={16'd4,16'd34,16'd2,16'd32,16'd32})
                $fatal(1,"coverage id=%0d mask=%h",bench.id,seen);
            $display("SM id=%0d P=256 A=16 rows=32 batches=34",bench.id);
        end
    end
endmodule
