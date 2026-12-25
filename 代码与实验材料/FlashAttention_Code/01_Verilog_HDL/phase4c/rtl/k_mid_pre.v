`timescale 1ns/1ps
// Phase 4C four-channel K midpoint preprocessor.
// Frame: 16 rows x 32 columns of 16-bit raw UQ8.8 K codes (512 values).
// Input: 128 valid beats, 4 consecutive columns per beat, low 16 bits = low column.
// Pass 1: cache 8192 raw bits, initialize/update 32 column min/max (first row init).
// Pass 2: R = 2K - max - min in explicit signed 18-bit arithmetic, value R/512,
//         encode |R| to E4M3FN RNE, attach sign, zero is positive zero.
// Output: 128 valid beats of four 8-bit codes, same order, low byte = low column.
// Synchronous active-low reset; input ready/valid; output sink always ready.
// Registers after the frame-buffer read split the read, arithmetic, normalize/round
// decision and final add/pack stages; functional sequence and codes are unchanged.
module k_mid_pre (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        in_valid,
    output wire        in_ready,
    input  wire [63:0] in_word,
    output reg         out_valid,
    output reg  [31:0] out_word
);
    localparam [1:0] S_LOAD = 2'd0;
    localparam [1:0] S_DRAIN = 2'd1;
    localparam [1:0] S_ISSUE = 2'd2;
    localparam [1:0] S_FLUSH = 2'd3;

    reg [1:0] state;
    reg [6:0] wr_idx;
    reg [6:0] rd_idx;
    reg [1:0] flush_cnt;

    // 128 x 64-bit single frame cache = 8192 raw bits (single write port, one read port).
    reg [63:0] frame_buf [0:127];
    // 32 columns x 16-bit min/max; first row initializes each column.
    reg [15:0] min_mem [0:31];
    reg [15:0] max_mem [0:31];

    assign in_ready = rst_n && (state == S_LOAD);

    wire [15:0] din0 = in_word[15:0];
    wire [15:0] din1 = in_word[31:16];
    wire [15:0] din2 = in_word[47:32];
    wire [15:0] din3 = in_word[63:48];
    wire [4:0] wcol0 = {wr_idx[2:0], 2'b00};
    wire [4:0] wcol1 = wcol0 + 5'd1;
    wire [4:0] wcol2 = wcol0 + 5'd2;
    wire [4:0] wcol3 = wcol0 + 5'd3;

    // Combinational E4M3FN positive normalization + RNE decision.
    // Returns {round_up, base_code[7:0]} for magnitude in 1/512 units.
    // Input is |R| (0..65535), never pre-divided by two.
    function automatic [8:0] enc_base_up;
        input [15:0] mag;
        integer i;
        integer h;
        integer sh;
        reg [3:0] e;
        reg [3:0] frac;
        reg [15:0] rem;
        reg [15:0] half;
        reg [15:0] mask;
        reg [15:0] sig16;
        reg up;
        reg [7:0] base;
        begin
            if (mag < 16'd8) begin
                enc_base_up = {1'b0, 5'b00000, mag[2:0]};
            end else begin
                h = 0;
                for (i = 0; i < 16; i = i + 1)
                    if (mag[i]) h = i;
                sh = h - 3;
                sig16 = mag >> sh;
                frac = sig16[2:0];
                e = h - 2;
                up = 1'b0;
                if (sh > 0) begin
                    mask = (16'd1 << sh) - 16'd1;
                    rem = mag & mask;
                    half = 16'd1 << (sh - 1);
                    if ((rem > half) || ((rem == half) && frac[0]))
                        up = 1'b1;
                end
                base = {1'b0, e, 3'b000} | {5'b00000, frac};
                enc_base_up = {up, base};
            end
        end
    endfunction

    wire [63:0] rd_word = frame_buf[rd_idx];
    wire [4:0] rcol0 = {rd_idx[2:0], 2'b00};
    wire [4:0] rcol1 = rcol0 + 5'd1;
    wire [4:0] rcol2 = rcol0 + 5'd2;
    wire [4:0] rcol3 = rcol0 + 5'd3;

    // Stage A: registers the async frame-buffer read and column extrema.
    reg [63:0] a_word;
    reg [15:0] a_min0, a_min1, a_min2, a_min3;
    reg [15:0] a_max0, a_max1, a_max2, a_max3;
    reg a_valid;

    // Stage B1: explicit signed 18-bit residual and magnitude/sign registers.
    wire signed [17:0] k0_18 = $signed({2'b00, a_word[15:0]});
    wire signed [17:0] k1_18 = $signed({2'b00, a_word[31:16]});
    wire signed [17:0] k2_18 = $signed({2'b00, a_word[47:32]});
    wire signed [17:0] k3_18 = $signed({2'b00, a_word[63:48]});

    wire signed [17:0] r0_18 = (k0_18 + k0_18) - $signed({2'b00, a_max0}) - $signed({2'b00, a_min0});
    wire signed [17:0] r1_18 = (k1_18 + k1_18) - $signed({2'b00, a_max1}) - $signed({2'b00, a_min1});
    wire signed [17:0] r2_18 = (k2_18 + k2_18) - $signed({2'b00, a_max2}) - $signed({2'b00, a_min2});
    wire signed [17:0] r3_18 = (k3_18 + k3_18) - $signed({2'b00, a_max3}) - $signed({2'b00, a_min3});

    wire [17:0] abs0 = r0_18[17] ? (~r0_18 + 18'd1) : r0_18;
    wire [17:0] abs1 = r1_18[17] ? (~r1_18 + 18'd1) : r1_18;
    wire [17:0] abs2 = r2_18[17] ? (~r2_18 + 18'd1) : r2_18;
    wire [17:0] abs3 = r3_18[17] ? (~r3_18 + 18'd1) : r3_18;

    reg [15:0] b1_abs0, b1_abs1, b1_abs2, b1_abs3;
    reg b1_sign0, b1_sign1, b1_sign2, b1_sign3;
    reg b1_valid;

    // Stage B2: normalization and round-decision registers.
    wire [8:0] eu0 = enc_base_up(b1_abs0);
    wire [8:0] eu1 = enc_base_up(b1_abs1);
    wire [8:0] eu2 = enc_base_up(b1_abs2);
    wire [8:0] eu3 = enc_base_up(b1_abs3);

    reg [8:0] b2_eu0, b2_eu1, b2_eu2, b2_eu3;
    reg b2_sign0, b2_sign1, b2_sign2, b2_sign3;
    reg b2_valid;

    // Stage B3: final round add, sign attach (zero stays +0) and packing.
    wire [7:0] p0 = b2_eu0[7:0] + {7'b0000000, b2_eu0[8]};
    wire [7:0] p1 = b2_eu1[7:0] + {7'b0000000, b2_eu1[8]};
    wire [7:0] p2 = b2_eu2[7:0] + {7'b0000000, b2_eu2[8]};
    wire [7:0] p3 = b2_eu3[7:0] + {7'b0000000, b2_eu3[8]};

    wire [7:0] code0 = b2_sign0 ? (8'h80 | p0) : p0;
    wire [7:0] code1 = b2_sign1 ? (8'h80 | p1) : p1;
    wire [7:0] code2 = b2_sign2 ? (8'h80 | p2) : p2;
    wire [7:0] code3 = b2_sign3 ? (8'h80 | p3) : p3;

    always @(posedge clk) begin
        if (!rst_n) begin
            state <= S_LOAD;
            wr_idx <= 7'd0;
            rd_idx <= 7'd0;
            flush_cnt <= 2'd0;
            a_valid <= 1'b0;
            b1_valid <= 1'b0;
            b2_valid <= 1'b0;
            out_valid <= 1'b0;
            out_word <= 32'd0;
        end else begin
            // Valid pipeline shifts every cycle; data registers update only on valid.
            a_valid <= (state == S_ISSUE);
            b1_valid <= a_valid;
            b2_valid <= b1_valid;
            out_valid <= b2_valid;

            if (state == S_ISSUE) begin
                a_word <= rd_word;
                a_min0 <= min_mem[rcol0]; a_max0 <= max_mem[rcol0];
                a_min1 <= min_mem[rcol1]; a_max1 <= max_mem[rcol1];
                a_min2 <= min_mem[rcol2]; a_max2 <= max_mem[rcol2];
                a_min3 <= min_mem[rcol3]; a_max3 <= max_mem[rcol3];
            end
            if (a_valid) begin
                b1_abs0 <= abs0[15:0]; b1_sign0 <= r0_18[17];
                b1_abs1 <= abs1[15:0]; b1_sign1 <= r1_18[17];
                b1_abs2 <= abs2[15:0]; b1_sign2 <= r2_18[17];
                b1_abs3 <= abs3[15:0]; b1_sign3 <= r3_18[17];
            end
            if (b1_valid) begin
                b2_eu0 <= eu0; b2_sign0 <= b1_sign0;
                b2_eu1 <= eu1; b2_sign1 <= b1_sign1;
                b2_eu2 <= eu2; b2_sign2 <= b1_sign2;
                b2_eu3 <= eu3; b2_sign3 <= b1_sign3;
            end
            if (b2_valid)
                out_word <= {code3, code2, code1, code0};

            case (state)
                S_LOAD: begin
                    if (in_valid) begin
                        frame_buf[wr_idx] <= in_word;
                        if (wr_idx[6:3] == 4'd0) begin
                            min_mem[wcol0] <= din0; max_mem[wcol0] <= din0;
                            min_mem[wcol1] <= din1; max_mem[wcol1] <= din1;
                            min_mem[wcol2] <= din2; max_mem[wcol2] <= din2;
                            min_mem[wcol3] <= din3; max_mem[wcol3] <= din3;
                        end else begin
                            if (din0 < min_mem[wcol0]) min_mem[wcol0] <= din0;
                            if (din0 > max_mem[wcol0]) max_mem[wcol0] <= din0;
                            if (din1 < min_mem[wcol1]) min_mem[wcol1] <= din1;
                            if (din1 > max_mem[wcol1]) max_mem[wcol1] <= din1;
                            if (din2 < min_mem[wcol2]) min_mem[wcol2] <= din2;
                            if (din2 > max_mem[wcol2]) max_mem[wcol2] <= din2;
                            if (din3 < min_mem[wcol3]) min_mem[wcol3] <= din3;
                            if (din3 > max_mem[wcol3]) max_mem[wcol3] <= din3;
                        end
                        if (wr_idx == 7'd127) begin
                            wr_idx <= 7'd0;
                            state <= S_DRAIN;
                        end else begin
                            wr_idx <= wr_idx + 7'd1;
                        end
                    end
                end
                S_DRAIN: begin
                    rd_idx <= 7'd0;
                    state <= S_ISSUE;
                end
                S_ISSUE: begin
                    if (rd_idx == 7'd127) begin
                        rd_idx <= 7'd0;
                        flush_cnt <= 2'd0;
                        state <= S_FLUSH;
                    end else begin
                        rd_idx <= rd_idx + 7'd1;
                    end
                end
                S_FLUSH: begin
                    if (flush_cnt == 2'd2) begin
                        flush_cnt <= 2'd0;
                        state <= S_LOAD;
                    end else begin
                        flush_cnt <= flush_cnt + 2'd1;
                    end
                end
                default: state <= S_LOAD;
            endcase
        end
    end
endmodule
