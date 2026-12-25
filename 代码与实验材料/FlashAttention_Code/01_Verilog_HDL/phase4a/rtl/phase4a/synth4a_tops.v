`timescale 1ns/1ps
// Phase 4A synthesis-only tops that expose every module input and observable output.
// These wrappers contain no testbench logic, constants or debug counters.
module synth_dot_ref (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [15:0] a,
    input  [15:0] b,
    output        out_valid,
    output [36:0] s_raw
);
    dot32_4a #(.W(16), .SUM_F(16), .SHIFT(0)) u_dot (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw));
endmodule

module synth_dot_qkv4 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [11:0] a,
    input  [11:0] b,
    output        out_valid,
    output [36:0] s_raw
);
    dot32_4a #(.W(12), .SUM_F(8), .SHIFT(8)) u_dot (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw));
endmodule

module synth_dot_qkv2 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [9:0]  a,
    input  [9:0]  b,
    output        out_valid,
    output [36:0] s_raw
);
    dot32_4a #(.W(10), .SUM_F(4), .SHIFT(12)) u_dot (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw));
endmodule

module synth_dot_qkv0 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [7:0]  a,
    input  [7:0]  b,
    output        out_valid,
    output [36:0] s_raw
);
    dot32_4a #(.W(8), .SUM_F(0), .SHIFT(16)) u_dot (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw));
endmodule

module synth_quant_uq8_4_rne (
    input         clk,
    input         rst_n,
    input         valid_in,
    input  [15:0] x,
    output        valid_out,
    output [11:0] narrow,
    output [15:0] backfill,
    output        sat
);
    quantizer4a_reg #(.SRC_I(8), .SRC_F(8), .DST_I(8), .DST_F(4), .RNE(1)) u_q (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(x),
        .valid_out(valid_out), .narrow(narrow), .backfill(backfill), .sat(sat));
endmodule

module synth_quant_uq8_4_floor (
    input         clk,
    input         rst_n,
    input         valid_in,
    input  [15:0] x,
    output        valid_out,
    output [11:0] narrow,
    output [15:0] backfill,
    output        sat
);
    quantizer4a_reg #(.SRC_I(8), .SRC_F(8), .DST_I(8), .DST_F(4), .RNE(0)) u_q (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(x),
        .valid_out(valid_out), .narrow(narrow), .backfill(backfill), .sat(sat));
endmodule

module synth_quant_uq2_6_rne (
    input         clk,
    input         rst_n,
    input         valid_in,
    input  [15:0] x,
    output        valid_out,
    output [7:0]  narrow,
    output [15:0] backfill,
    output        sat
);
    quantizer4a_reg #(.SRC_I(8), .SRC_F(8), .DST_I(2), .DST_F(6), .RNE(1)) u_q (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(x),
        .valid_out(valid_out), .narrow(narrow), .backfill(backfill), .sat(sat));
endmodule

module synth_quant_uq1_15_to_uq1_7_rne (
    input         clk,
    input         rst_n,
    input         valid_in,
    input  [15:0] x,
    output        valid_out,
    output [7:0]  narrow,
    output [15:0] backfill,
    output        sat
);
    quantizer4a_reg #(.SRC_I(1), .SRC_F(15), .DST_I(1), .DST_F(7), .RNE(1)) u_q (
        .clk(clk), .rst_n(rst_n), .valid_in(valid_in), .x(x),
        .valid_out(valid_out), .narrow(narrow), .backfill(backfill), .sat(sat));
endmodule
