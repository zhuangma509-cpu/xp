`timescale 1ns/1ps
`default_nettype none
// Two E4M3 codes to an exact signed integer times 2^-18.
// Each finite operand is sign * mant * 2^shift * 2^-9.
// A NaN sets out_nan and forces a zero payload. Signed zeros coalesce.
module fp8_mul (
    input  wire               clk, rst_n, ce, in_valid,
    input  wire [7:0]         in_a, in_b,
    output reg                out_valid,
    output reg signed [36:0]  out_prod,
    output reg                out_nan
);
    wire [3:0] ea = in_a[6:3];
    wire [3:0] eb = in_b[6:3];
    wire [3:0] ma = {|ea,in_a[2:0]};
    wire [3:0] mb = {|eb,in_b[2:0]};
    wire [3:0] sa = (ea == 0) ? 4'd0 : ea - 4'd1;
    wire [3:0] sb = (eb == 0) ? 4'd0 : eb - 4'd1;
    wire is_nan = (&in_a[6:0]) || (&in_b[6:0]);
    wire [7:0] mag = ma * mb;
    wire signed [8:0] pos = $signed({1'b0,mag});
    reg valid_d, nan_d;
    reg signed [8:0] coeff;
    reg [4:0] shift;

    always @(posedge clk) begin
        if (!rst_n) begin
            valid_d <= 1'b0;
            out_valid <= 1'b0;
        end else if (ce) begin
            valid_d <= in_valid;
            nan_d <= is_nan;
            shift <= {1'b0,sa} + {1'b0,sb};
            // Apply the sign to the small coefficient before alignment.
            coeff <= is_nan ? 9'sd0 : ((in_a[7] ^ in_b[7]) ? -pos : pos);
            out_valid <= valid_d;
            out_nan <= nan_d;
            out_prod <= $signed({{28{coeff[8]}},coeff}) <<< shift;
        end
    end
endmodule
`default_nettype wire
