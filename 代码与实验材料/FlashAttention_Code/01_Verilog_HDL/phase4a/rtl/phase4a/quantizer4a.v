`timescale 1ns/1ps
// Phase 4A parameterized unsigned fixed-point quantizer.
//
// Source value x is unsigned UQ(SRC_I).(SRC_F) raw code; target narrow code is
// UQ(DST_I).(DST_F); backfill returns the narrow code shifted back to the
// original SRC_F scale (zero-extended to the original raw width). Saturation
// clamps to the target all-ones code and is checked with the rounding carry
// retained before truncation. DST_I <= SRC_I and DST_F <= SRC_F.
module quantizer4a #(
    parameter integer SRC_I = 8,
    parameter integer SRC_F = 8,
    parameter integer DST_I = 8,
    parameter integer DST_F = 4,
    parameter integer RNE   = 1
)(
    input  wire [SRC_I+SRC_F-1:0] x,
    output wire [DST_I+DST_F-1:0] narrow,
    output wire [SRC_I+SRC_F-1:0] backfill,
    output wire                   sat
);
    localparam integer SW   = SRC_I + SRC_F;
    localparam integer NW   = DST_I + DST_F;
    localparam integer DROP = SRC_F - DST_F;
    localparam integer QW   = SW - DROP; // == SRC_I + DST_F, always >= NW

    localparam [SW-1:0] MAX_NW_SW = ({SW{1'b1}} >> (SW - NW));
    // Width QW+1 keeps the rounding carry; shift amount QW+1-NW >= 1.
    localparam [QW:0] MAX_EXT = ({QW+1{1'b1}} >> (QW + 1 - NW));

    generate
        if (DROP == 0) begin : g_nodrop
            wire [SW-1:0] max_nw;
            wire          sat_i;
            wire [NW-1:0] narrow_i;
            assign max_nw = MAX_NW_SW;
            assign sat_i = (x > max_nw);
            assign narrow_i = sat_i ? {NW{1'b1}} : x[NW-1:0];
            assign narrow = narrow_i;
            assign backfill = narrow_i;
            assign sat = sat_i;
        end else begin : g_drop
            localparam [DROP-1:0] ONE_D = ({{DROP{1'b0}}} + 1'b1);
            localparam [DROP-1:0] HALF  = (ONE_D << (DROP - 1));
            wire [QW-1:0]  q;
            wire [DROP-1:0] r;
            wire           round_inc;
            wire [QW:0]    q_inc;
            wire           sat_i;
            wire [QW:0]    clamped;
            wire [NW-1:0]  narrow_i;
            assign q = x[SW-1:DROP];
            assign r = x[DROP-1:0];
            assign round_inc = (RNE != 0) &&
                               ((r > HALF) || ((r == HALF) && q[0]));
            assign q_inc = {1'b0, q} + {{QW{1'b0}}, round_inc};
            assign sat_i = (q_inc > MAX_EXT);
            assign clamped = sat_i ? MAX_EXT : q_inc;
            assign narrow_i = sat_i ? {NW{1'b1}} : clamped[NW-1:0];
            assign narrow = narrow_i;
            assign backfill = ({{(SW-NW){1'b0}}, narrow_i}) << DROP;
            assign sat = sat_i;
        end
    endgenerate
endmodule

// Registered boundary: valid_in sampled with x; valid_out and outputs update
// on the next rising edge (explicit latency = 1 clock). Synchronous active-low
// reset clears valid_out and data registers. Data is held when valid_in is low.
module quantizer4a_reg #(
    parameter integer SRC_I = 8,
    parameter integer SRC_F = 8,
    parameter integer DST_I = 8,
    parameter integer DST_F = 4,
    parameter integer RNE   = 1
)(
    input  wire                   clk,
    input  wire                   rst_n,
    input  wire                   valid_in,
    input  wire [SRC_I+SRC_F-1:0] x,
    output reg                    valid_out,
    output reg  [DST_I+DST_F-1:0] narrow,
    output reg  [SRC_I+SRC_F-1:0] backfill,
    output reg                    sat
);
    wire [DST_I+DST_F-1:0] narrow_w;
    wire [SRC_I+SRC_F-1:0] backfill_w;
    wire                   sat_w;
    quantizer4a #(
        .SRC_I(SRC_I), .SRC_F(SRC_F), .DST_I(DST_I), .DST_F(DST_F), .RNE(RNE)
    ) u_core (
        .x(x), .narrow(narrow_w), .backfill(backfill_w), .sat(sat_w)
    );
    always @(posedge clk) begin
        if (!rst_n) begin
            valid_out <= 1'b0;
            narrow    <= {DST_I+DST_F{1'b0}};
            backfill  <= {SRC_I+SRC_F{1'b0}};
            sat       <= 1'b0;
        end else begin
            valid_out <= valid_in;
            if (valid_in) begin
                narrow   <= narrow_w;
                backfill <= backfill_w;
                sat      <= sat_w;
            end
        end
    end
endmodule
