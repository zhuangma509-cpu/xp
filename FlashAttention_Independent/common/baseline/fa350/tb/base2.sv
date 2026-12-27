`timescale 1ns/1ps
// The course bench is unmodified. Bind only its DUT, never the default LUT mode.
module tb_base2;
    tb_flash_attention course();
    defparam course.dut.EXP_MODE = 1;
    initial if (course.dut.EXP_MODE != 1) $fatal(1, "EXP_MODE must be BASE2");
endmodule
