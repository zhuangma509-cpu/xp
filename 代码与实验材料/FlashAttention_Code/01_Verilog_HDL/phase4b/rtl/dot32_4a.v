`timescale 1ns/1ps
// Phase 4A standalone parameterized unsigned 32-term serial dot-product unit.
//
// Two pipeline stages:
//   stage 1: accepts one pair (a,b) when in_valid; registers WxW product and
//            the last-term flag (32nd accepted beat). Bubbles do not advance
//            the beat counter.
//   stage 2: accumulates products into ACC_W=2W+5 bits; on the last term
//            registers the full sum, asserts out_valid for one cycle, clears
//            the accumulator so the next beat can start a new transaction
//            immediately (II=1).
// First accepted beat to out_valid: 32 beats + 1 accumulator/output register
// edge = 33 capture edges (out_valid is one cycle after the 32nd input beat).
// Synchronous active-low reset has priority and clears count, pipeline flags,
// accumulator, sum and out_valid. The multiplier result is never widened/
// backfilled; only zero-extension to ACC_W and to 37 bits before SHIFT occurs.
module dot32_4a #(
    parameter integer W     = 16,
    parameter integer SUM_F = 16,
    parameter integer SHIFT = 0
)(
    input  wire          clk,
    input  wire          rst_n,
    input  wire          in_valid,
    input  wire [W-1:0]  a,
    input  wire [W-1:0]  b,
    output wire          out_valid,
    output wire [36:0]   s_raw
);
    localparam integer ACC_W = 2 * W + 5;

    reg                  prod_valid_r;
    reg                  prod_last_r;
    reg [2*W-1:0]        prod_r;
    reg [4:0]            in_count;

    reg [ACC_W-1:0]      acc_r;
    reg [ACC_W-1:0]      sum_r;
    reg                  out_valid_r;

    wire [ACC_W-1:0] prod_ext;
    wire [ACC_W-1:0] next_sum;
    assign prod_ext = {{5{1'b0}}, prod_r};
    assign next_sum = acc_r + prod_ext;

    always @(posedge clk) begin
        if (!rst_n) begin
            prod_valid_r <= 1'b0;
            prod_last_r  <= 1'b0;
            prod_r       <= {2*W{1'b0}};
            in_count     <= 5'd0;
        end else begin
            prod_valid_r <= in_valid;
            if (in_valid) begin
                prod_r      <= a * b;
                prod_last_r <= (in_count == 5'd31);
                if (in_count == 5'd31)
                    in_count <= 5'd0;
                else
                    in_count <= in_count + 5'd1;
            end else begin
                prod_last_r <= 1'b0;
            end
        end
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            acc_r       <= {ACC_W{1'b0}};
            sum_r       <= {ACC_W{1'b0}};
            out_valid_r <= 1'b0;
        end else begin
            out_valid_r <= 1'b0;
            if (prod_valid_r) begin
                if (prod_last_r) begin
                    sum_r       <= next_sum;
                    out_valid_r <= 1'b1;
                    acc_r       <= {ACC_W{1'b0}};
                end else begin
                    acc_r <= next_sum;
                end
            end
        end
    end

    assign out_valid = out_valid_r;
    assign s_raw = ({{37{1'b0}}} | sum_r) << SHIFT;
endmodule
