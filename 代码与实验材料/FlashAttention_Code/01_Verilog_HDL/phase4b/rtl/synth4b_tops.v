`timescale 1ns/1ps
// Phase 4B static OOC synthesis tops.
// Vivado 2018.1 generic override on synth_design is avoided by using one
// explicit wrapper per target; every wrapper exposes all DUT inputs/outputs.
module synth_enc8 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [15:0] x,
    output        out_valid,
    output [7:0]  code
);
    enc8 u_dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .x(x),
                .out_valid(out_valid), .code(code));
endmodule

module synth_dot0 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [7:0]  a,
    input  [7:0]  b,
    output        out_valid,
    output        invalid,
    output signed [41:0] sum
);
    dot8 #(.MODE(0)) u_dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                            .a(a), .b(b), .out_valid(out_valid),
                            .invalid(invalid), .sum(sum));
endmodule

module synth_dot1 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [7:0]  a,
    input  [7:0]  b,
    output        out_valid,
    output        invalid,
    output signed [41:0] sum
);
    dot8 #(.MODE(1)) u_dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                            .a(a), .b(b), .out_valid(out_valid),
                            .invalid(invalid), .sum(sum));
endmodule

module synth_dot2 (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [7:0]  a,
    input  [7:0]  b,
    output        out_valid,
    output        invalid,
    output signed [41:0] sum
);
    dot8 #(.MODE(2)) u_dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                            .a(a), .b(b), .out_valid(out_valid),
                            .invalid(invalid), .sum(sum));
endmodule

module synth_tile4 (
    input          clk,
    input          rst_n,
    input          in_valid,
    input  [31:0]  q,
    input  [31:0]  k,
    output         row_valid,
    output [2:0]   row_id,
    output [167:0] row_sum,
    output [3:0]   row_err
);
    tile #(.N(4)) u_dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                         .q(q), .k(k), .row_valid(row_valid), .row_id(row_id),
                         .row_sum(row_sum), .row_err(row_err));
endmodule

module synth_tile8 (
    input          clk,
    input          rst_n,
    input          in_valid,
    input  [63:0]  q,
    input  [63:0]  k,
    output         row_valid,
    output [2:0]   row_id,
    output [335:0] row_sum,
    output [7:0]   row_err
);
    tile #(.N(8)) u_dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                         .q(q), .k(k), .row_valid(row_valid), .row_id(row_id),
                         .row_sum(row_sum), .row_err(row_err));
endmodule

// Phase 4A fixed-point controls, identical W/SUM_F/SHIFT parameters as 4A.
module synth_dot_ref (
    input         clk,
    input         rst_n,
    input         in_valid,
    input  [15:0] a,
    input  [15:0] b,
    output        out_valid,
    output [36:0] s_raw
);
    dot32_4a #(.W(16), .SUM_F(16), .SHIFT(0)) u_dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw));
endmodule

module synth_dot_qkv0 (
    input        clk,
    input        rst_n,
    input        in_valid,
    input  [7:0] a,
    input  [7:0] b,
    output       out_valid,
    output [36:0] s_raw
);
    dot32_4a #(.W(8), .SUM_F(0), .SHIFT(16)) u_dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .a(a), .b(b),
        .out_valid(out_valid), .s_raw(s_raw));
endmodule
