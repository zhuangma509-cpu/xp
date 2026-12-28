`timescale 1ns/1ps
`default_nettype none
// A real course-format Q/K lane. Two UQ8.8 inputs per accepted cycle.
// The scalar score uses the exact dot-product scale. The quantization
// inexact flag is sticky over both inputs of the current prefix.
module fp8_qk (
    input  wire               clk, rst_n, ce, in_valid,
    input  wire [15:0]        in_a, in_b,
    input  wire [7:0]         in_tag,
    input  wire               in_first, in_last,
    output wire               out_valid,
    output wire signed [41:0] out_sum,
    output wire [7:0]         out_tag,
    output wire               out_last, out_nan,
    output reg                out_inexact
);
    wire qv, kv, qix, kix;
    wire [7:0] q, k;
    fp8_quant q_enc(.clk(clk), .rst_n(rst_n), .ce(ce), .in_valid(in_valid),
                    .in_uq(in_a), .out_valid(qv), .out_fp(q), .out_inexact(qix));
    fp8_quant k_enc(.clk(clk), .rst_n(rst_n), .ce(ce), .in_valid(in_valid),
                    .in_uq(in_b), .out_valid(kv), .out_fp(k), .out_inexact(kix));

    reg [9:0] meta1, meta2;
    reg seen, seen_d;
    always @(posedge clk) begin
        if (!rst_n) begin
            seen <= 1'b0;
            seen_d <= 1'b0;
            out_inexact <= 1'b0;
        end else if (ce) begin
            meta1 <= {in_first,in_last,in_tag};
            meta2 <= meta1;
            if (qv && kv)
                seen <= qix || kix || (!meta2[9] && seen);
            seen_d <= seen;
            out_inexact <= seen_d;
        end
    end
    fp8_dot mac(.clk(clk), .rst_n(rst_n), .ce(ce), .in_valid(qv && kv),
                .in_a(q), .in_b(k), .in_tag(meta2[7:0]),
                .in_first(meta2[9]), .in_last(meta2[8]),
                .out_valid(out_valid), .out_sum(out_sum), .out_tag(out_tag),
                .out_last(out_last), .out_nan(out_nan));
endmodule
`default_nettype wire
