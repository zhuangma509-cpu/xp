`timescale 1ns/1ps
`define CC tb_flash_attention.dut.core
module guard_mon;
    localparam LAST=`STAGES+1;
    initial if(tb_flash_attention.dut.EXP_MODE!==1) $fatal(1,"bad default mode");
    for(genvar j=0;j<4;j=j+1) begin : lane
        always @(posedge tb_flash_attention.clk)
            if(`CC.run && `CC.live[LAST]) begin
                $display("GUARD %h %h %h %h %h %h %h",
                   `CC.ids[LAST],j[1:0],`CC.math[j].unit.den[16],
                   `CC.math[j].unit.guard_r,`CC.math[j].unit.full_tie,
                   `CC.math[j].unit.bits[16],`CC.math[j].unit.y);
            end
    end
endmodule
