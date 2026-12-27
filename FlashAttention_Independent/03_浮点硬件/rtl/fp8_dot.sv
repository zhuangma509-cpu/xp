`timescale 1ns/1ps
`default_nettype none
// One non-interleaved stream, length 1..32. Each valid result is a
// prefix including the current product. FIRST restarts the vector.
// LAST and TAG are aligned metadata. Invalid beats never affect the sum.
module fp8_dot (
    input  wire               clk, rst_n, ce, in_valid,
    input  wire [7:0]         in_a, in_b, in_tag,
    input  wire               in_first, in_last,
    output reg                out_valid,
    output reg signed [41:0]  out_sum,
    output reg  [7:0]         out_tag,
    output reg                out_last, out_nan
);
    wire pv, pn;
    wire signed [36:0] prod;
    fp8_mul mul(.clk(clk), .rst_n(rst_n), .ce(ce), .in_valid(in_valid),
                .in_a(in_a), .in_b(in_b), .out_valid(pv),
                .out_prod(prod), .out_nan(pn));

    reg [9:0] meta1, meta2;
    wire poison = pn || (!meta2[9] && out_nan);
    wire signed [41:0] prev = meta2[9] ? 42'sd0 : out_sum;
    wire signed [41:0] term = $signed({{5{prod[36]}},prod});
    always @(posedge clk) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
            out_sum <= 42'sd0;
            out_nan <= 1'b0;
        end else if (ce) begin
            meta1 <= {in_first,in_last,in_tag};
            meta2 <= meta1;
            out_valid <= pv;
            if (pv) begin
                out_nan <= poison;
                out_sum <= poison ? 42'sd0 : prev + term;
                {out_last,out_tag} <= meta2[8:0];
            end
        end
    end
endmodule
`default_nettype wire
