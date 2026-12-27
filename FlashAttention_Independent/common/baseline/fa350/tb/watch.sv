`timescale 1ns/1ps
// The original course TB stays a simulation root in Icarus. Only override
// the static parameter. All clocked checks are passive observers.
`define T tb_flash_attention
module watch;
    defparam tb_flash_attention.dut.EXP_MODE = 1;
    initial if (tb_flash_attention.dut.EXP_MODE != 1) $fatal(1, "EXP_MODE must be BASE2");
    integer t=0;
    wire [127:0] data=`T.dut_wr_mode ? `T.dut_wdata : `T.sram_rdata;
    always @(posedge `T.clk) begin
        if(`T.rst_n && `T.tb_owns_sram && {`T.dut_en,`T.dut_wr_mode} !== 9'd0)
            $fatal(1,"unframed DUT access");
        if(`T.start)begin
            if(t!=0)$fatal(1,"repeated start");
            t=1;
        end else if(t>0)t=t+1;
        if(t && !`T.tb_owns_sram)begin
            if((^{`T.dut_en,`T.dut_wr_mode})===1'bx ||
               (`T.dut_en!='0 && `T.dut_en!='1) || (`T.dut_wr_mode && `T.dut_en!='1))$fatal(1,"bad control");
            if(`T.dut_en=='1)begin
                if((^{`T.dut_addr,data})===1'bx)$fatal(1,"unknown active transfer");
                $display("BUS %0d %b %022h %032h",t,`T.dut_wr_mode,`T.dut_addr,data);
            end
        end
        #1;
        if(t && !`T.tb_owns_sram)begin
            if({`T.busy,`T.done}===2'b01)$display("DONE %0d",t);
            else if({`T.busy,`T.done}!==2'b10)$fatal(1,"invalid state");
        end
        if(t && `T.tb_owns_sram && {`T.busy,`T.done}!==2'b00)$fatal(1,"not idle");
    end
endmodule
