`timescale 1ns/1ps
// Phase 4C streaming comparison: four parallel formal enc8 blocks.
// Same frame interface as k_mid_pre, no cache, no frame boundary handling.
// Input: 4 x 16-bit raw UQ8.8 values per beat, low channel = low column.
// Output: 4 x 8-bit direct E4M3FN codes per beat, low byte = low column.
module k_direct4 (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        in_valid,
    output wire        in_ready,
    input  wire [63:0] in_word,
    output wire        out_valid,
    output wire [31:0] out_word
);
    assign in_ready = rst_n;
    wire [3:0] ov;
    wire [7:0] c0, c1, c2, c3;
    wire take = in_valid && in_ready;

    enc8 u_e0 (.clk(clk), .rst_n(rst_n), .in_valid(take), .x(in_word[15:0]),
               .out_valid(ov[0]), .code(c0));
    enc8 u_e1 (.clk(clk), .rst_n(rst_n), .in_valid(take), .x(in_word[31:16]),
               .out_valid(ov[1]), .code(c1));
    enc8 u_e2 (.clk(clk), .rst_n(rst_n), .in_valid(take), .x(in_word[47:32]),
               .out_valid(ov[2]), .code(c2));
    enc8 u_e3 (.clk(clk), .rst_n(rst_n), .in_valid(take), .x(in_word[63:48]),
               .out_valid(ov[3]), .code(c3));

    assign out_valid = ov[0];
    assign out_word = {c3, c2, c1, c0};
endmodule
