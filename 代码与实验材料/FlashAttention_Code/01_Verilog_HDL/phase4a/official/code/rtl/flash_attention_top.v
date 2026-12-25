`timescale 1ns/1ps

// Fixed problem size: N=16, d=32, one head, unsigned UQ8.8 Q/K/V and output.
// The external SRAM holds Q, K, V and O. One internal SRAM holds the working tile.
module flash_attention_top (
    input              clk,
    input              rst_n,
    input              start,
    output reg         busy,
    output reg         done,

    input      [10:0]  q_base_addr,
    input      [10:0]  k_base_addr,
    input      [10:0]  v_base_addr,
    input      [10:0]  out_base_addr,
    output             sram_wr_mode,
    output     [7:0]   sram_en,
    output     [87:0]  sram_addr,
    output     [127:0] sram_wdata,
    input      [127:0] sram_rdata
);




endmodule
