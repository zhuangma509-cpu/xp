`timescale 1ns/1ps
// Single-lane combinational direct-table Exp unit (EXP_MODE=0).
// d_raw is 37-bit unsigned UQ21.16; exp_raw is 16-bit UQ1.15.
module exp_lane_lut (
    input  wire [36:0] d_raw,
    output wire [15:0] exp_raw
);
    localparam [36:0] LUT_THRESH = 37'd524288;
    wire over = (d_raw > LUT_THRESH);
    wire [36:0] d_eff = over ? 37'd0 : d_raw;
    // 255*d fits 28 bits; keep explicit width 45 before shift/subtract.
    wire [44:0] d45 = {8'b0, d_eff};
    wire [44:0] num = (d45 << 8) - d45;
    wire [44:0] q = num >> 19;
    wire [18:0] r = num[18:0];
    wire [19:0] two_r = {r, 1'b0};
    wire rup = (two_r > 20'd524288) || ((two_r == 20'd524288) && q[0]);
    wire [44:0] idx_full = q + {44'd0, rup};
    wire [7:0] idx = over ? 8'd0 : idx_full[7:0];
    wire [15:0] rom_val;
    exp_rom_lut u_rom (.addr(idx), .data(rom_val));
    assign exp_raw = over ? 16'd0 : rom_val;
endmodule
