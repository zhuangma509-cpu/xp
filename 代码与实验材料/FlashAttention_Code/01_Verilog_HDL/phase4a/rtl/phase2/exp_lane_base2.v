`timescale 1ns/1ps
// Single-lane combinational base-2 table Exp unit (EXP_MODE=1).
// t = RNE(d_raw * 94548 / 2^24), j=t[7:0], k=t[13:8],
// out = RNE(ROM_base2[j] / 2^k), with d_raw >= 1048576 -> 0.
module exp_lane_base2 (
    input  wire [36:0] d_raw,
    output reg  [15:0] exp_raw
);
    localparam [36:0] BASE2_THRESH = 37'd1048576;
    wire over = (d_raw >= BASE2_THRESH);
    wire [36:0] d_eff = over ? 37'd0 : d_raw;
    wire [49:0] prod = {13'b0, d_eff} * 50'd94548;
    wire [49:0] t_q = prod >> 24;
    wire [23:0] t_r = prod[23:0];
    wire [24:0] two_r = {t_r, 1'b0};
    wire rup = (two_r > 25'd16777216) || ((two_r == 25'd16777216) && t_q[0]);
    wire [49:0] t_full = t_q + {49'd0, rup};
    wire [13:0] t = t_full[13:0];
    wire [7:0] j = t[7:0];
    wire [5:0] k = t[13:8];
    wire [15:0] rom_val;
    exp_rom_base2 u_rom (.addr(j), .data(rom_val));
    reg [16:0] den, qq, rem, half;
    always @* begin
        exp_raw = 16'd0;
        if (over) begin
            exp_raw = 16'd0;
        end else if (k == 6'd0) begin
            exp_raw = rom_val;
        end else if (k >= 6'd17) begin
            exp_raw = 16'd0; // rom_val <= 32768 < 0.5 * 2^17
        end else begin
            den = 17'd1 << k;
            qq = {1'b0, rom_val} >> k;
            rem = {1'b0, rom_val} & (den - 17'd1);
            half = 17'd1 << (k - 6'd1);
            if ((rem > half) || ((rem == half) && qq[0]))
                exp_raw = qq + 17'd1;
            else
                exp_raw = qq;
        end
    end
endmodule
