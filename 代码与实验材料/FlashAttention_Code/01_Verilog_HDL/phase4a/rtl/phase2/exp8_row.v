`timescale 1ns/1ps
// 8-lane registered Exp row wrapper. Each lane has its own ROM lookup so
// eight arbitrary d_raw values can be accepted every cycle (II=1).
module exp8_row #(
    parameter EXP_MODE = 0,
    parameter TAG_W = 16
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               in_valid,
    output wire               in_ready,
    input  wire [295:0]       in_d,     // lane i at [i*37 +: 37]
    input  wire [TAG_W-1:0]   in_tag,
    output reg                out_valid,
    input  wire               out_ready,
    output reg  [127:0]       out_exp,  // lane i at [i*16 +: 16]
    output reg  [TAG_W-1:0]   out_tag
);
    wire [127:0] exp_comb;
    genvar g;
    generate
        for (g = 0; g < 8; g = g + 1) begin : g_lane
            if (EXP_MODE == 0) begin : lut
                exp_lane_lut u_lane (
                    .d_raw(in_d[g*37 +: 37]),
                    .exp_raw(exp_comb[g*16 +: 16])
                );
            end else begin : base2
                exp_lane_base2 u_lane (
                    .d_raw(in_d[g*37 +: 37]),
                    .exp_raw(exp_comb[g*16 +: 16])
                );
            end
        end
    endgenerate

    assign in_ready = !out_valid || out_ready;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
            out_exp   <= 128'd0;
            out_tag   <= {TAG_W{1'b0}};
        end else if (in_ready) begin
            out_valid <= in_valid;
            if (in_valid) begin
                out_exp <= exp_comb;
                out_tag <= in_tag;
            end
        end
    end
endmodule
