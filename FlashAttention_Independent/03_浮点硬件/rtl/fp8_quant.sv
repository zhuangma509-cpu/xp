`timescale 1ns/1ps
`default_nettype none
// Unsigned UQ8.8 to OCP E4M3, no scaling. Two CE-enabled edges
// including acceptance. Rounding to nearest, ties to even (RNE).
module fp8_quant (
    input  wire        clk, rst_n, ce, in_valid,
    input  wire [15:0] in_uq,
    output reg         out_valid,
    output reg  [7:0]  out_fp,
    output reg         out_inexact
);
    function automatic [3:0] msb_index(input [15:0] x);
        integer i;
        begin
            msb_index = 4'd0;
            for (i=1; i<16; i=i+1)
                if (x[i]) msb_index = i[3:0];
        end
    endfunction

    reg valid_d;
    reg [15:0] raw;
    reg [3:0] p;
    // For p>=3: exponent p-8+7, leading one at bit 15, fraction at 14:12.
    // For raw 0..7 the positive FP8 codes are exactly twice the raw value.
    wire [14:0] norm = 15'(raw << (4'd15 - p));
    wire [6:0] floor_code = p < 3 ? {3'd0,raw[2:0],1'b0}
                                  : {(p - 4'd1),norm[14:12]};
    wire round_up = norm[11] && (|norm[10:0] || floor_code[0]);

    always @(posedge clk) begin
        if (!rst_n) begin
            valid_d <= 1'b0;
            out_valid <= 1'b0;
        end else if (ce) begin
            valid_d <= in_valid;
            raw <= in_uq;
            p <= msb_index(in_uq);
            out_valid <= valid_d;
            out_fp <= {1'b0,floor_code} + {7'd0,round_up};
            out_inexact <= |norm[11:0];
        end
    end
endmodule
`default_nettype wire
