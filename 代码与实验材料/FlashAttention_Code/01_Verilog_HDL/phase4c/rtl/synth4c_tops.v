`timescale 1ns/1ps
// Phase 4C static OOC synthesis wrappers exposing every DUT port.
module synth_k_mid_pre (
    input         clk,
    input         rst_n,
    input         in_valid,
    output        in_ready,
    input  [63:0] in_word,
    output        out_valid,
    output [31:0] out_word
);
    k_mid_pre u_dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .in_ready(in_ready),
        .in_word(in_word), .out_valid(out_valid), .out_word(out_word));
endmodule

module synth_k_direct4 (
    input         clk,
    input         rst_n,
    input         in_valid,
    output        in_ready,
    input  [63:0] in_word,
    output        out_valid,
    output [31:0] out_word
);
    k_direct4 u_dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .in_ready(in_ready),
        .in_word(in_word), .out_valid(out_valid), .out_word(out_word));
endmodule
