`timescale 1ns/1ps
// Simulation-only parameter override to run the untouched official tb_flash_attention
// and untouched frozen flash_attention_top in BASE2 mode (EXP_MODE=1, P=1, C=1).
// Not part of synthesis_sources.
module tb_override_base2;
    defparam tb_flash_attention.dut.EXP_MODE = 1;
endmodule
