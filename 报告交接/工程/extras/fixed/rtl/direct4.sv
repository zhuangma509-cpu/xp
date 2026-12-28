`timescale 1ns/1ps
// Compact PV storage for DROP=5,10,14. Inputs are unsigned full block sums.
// The proven input bound leaves at least 2^18 raw counts of headroom.
module pv_quant #(parameter integer DROP=10)(
 input wire [33:0] raw, output wire [33-DROP:0] b
);
 wire round_up=raw[DROP-1] && (raw[DROP] || (|raw[DROP-2:0]));
 assign b=raw[33:DROP]+round_up;
endmodule

// Two CE advances from partial reads to merged compact numerator.
module pv_merge #(parameter integer DROP=10)(
 input wire clk, ce, input wire [33-DROP:0] b0, b1,
 input wire [15:0] alpha, output reg [34-DROP:0] c
);
 localparam integer BW=34-DROP;
 reg [BW+15:0] scaled;
 reg [BW-1:0] addend;
 wire round_up=scaled[14] && (scaled[15] || (|scaled[13:0]));
 always @(posedge clk) if(ce) begin
   scaled<=b0*alpha;
   addend<=b1;
   c<={1'b0,addend}+scaled[BW+15:15]+round_up;
 end
endmodule
