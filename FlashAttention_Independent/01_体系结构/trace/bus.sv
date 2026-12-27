`timescale 1ns/1ps
`define B tb_flash_attention
module bus;
  integer t=0;
  always @(posedge `B.clk) begin
    if (`B.rst_n && !`B.tb_owns_sram) begin
      t=t+1;
      if (|`B.dut_en) begin
        if (`B.dut_en!==8'hff) $fatal(1,"short transfer t=%0d",t);
        $display("BUS %0d 0 %b %h %h",t,`B.dut_wr_mode,`B.dut_addr,
                 `B.dut_wr_mode?`B.dut_wdata:`B.sram_rdata);
      end
    end
  end
endmodule
`undef B
