`timescale 1ns/1ps
// Phase-3 35x21 unsigned multiplier lane, split 17+17+1 to use 2 DSP48E1.
// Input is sampled on the clock edge; p is updated after the third edge.
module p3_mul35 (
    input  wire        clk,
    input  wire [34:0] x,
    input  wire [20:0] y,
    output reg  [55:0] p
);
    reg [37:0] lo;
    reg [37:0] mi;
    reg [20:0] hi;
    reg [20:0] hi2;
    reg [54:0] a;

    always @(posedge clk) begin
        lo  <= x[16:0]  * y;
        mi  <= x[33:17] * y;
        hi  <= x[34] ? y : 21'd0;
        a   <= {17'd0, lo} + {mi, 17'd0};
        hi2 <= hi;
        p   <= {1'b0, a} + {1'b0, hi2, 34'd0};
    end
endmodule
