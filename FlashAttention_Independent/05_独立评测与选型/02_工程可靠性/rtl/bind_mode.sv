`timescale 1ns/1ps
// Second elaboration root solely for explicit parameter binding, no DUT probes.
module bind_mode;
    defparam tb_flash_attention.dut.EXP_MODE = `CHOSEN;
    initial if (tb_flash_attention.dut.EXP_MODE !== `CHOSEN) $fatal(1,"binding");
endmodule
