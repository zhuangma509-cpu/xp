`timescale 1ns/1ps
// Test-side flow monitor with deterministic first-error reporting.  It is a
// verification-only protocol/data checker; fault cases inject proxy faults on
// its inputs (expected mirror, tags, duplicate/missing beats, done timing,
// history handshake, state code) without modifying DUT RTL.
module p3_flow_monitor (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             clear,
    input  wire [31:0]      cycle,
    input  wire             active,
    input  wire [10:0]      out_base,

    // Write beat stream (8 lanes x 16-bit, as seen by SRAM/monitor proxy)
    input  wire             wr_valid,
    input  wire [7:0]       wr_en,
    input  wire [87:0]      wr_addr,
    input  wire [127:0]     wr_data,
    input  wire             wr_tag_qb,
    input  wire [1:0]       wr_tag_f,
    input  wire [2:0]       wr_tag_row,

    // Completion handshake and FSM state observation
    input  wire             done,
    input  wire             busy,
    input  wire [4:0]       state,

    // Backend history / PV handshake observation
    input  wire             pv_valid,
    input  wire             pv_ready,
    input  wire             pv_qb,
    input  wire             pv_kb,
    input  wire [1:0]       pv_f,
    input  wire [2:0]       pv_row,
    input  wire             hist_wr_valid,
    input  wire             hist_wr_qb,
    input  wire [1:0]       hist_wr_f,
    input  wire [2:0]       hist_wr_row,

    // Test-side expected mirror load port
    input  wire             exp_we,
    input  wire [8:0]       exp_waddr,
    input  wire [15:0]      exp_wdata,

    // First-error report
    output reg              err_valid,
    output reg  [7:0]       err_kind,
    output reg  [31:0]      err_cycle,
    output reg  [15:0]      err_addr,
    output reg  [31:0]      err_exp,
    output reg  [31:0]      err_actual,
    output reg  [15:0]      written_count,
    output reg  [15:0]      beat_count,
    output reg              legal_done_seen
);
    localparam [7:0] K_EXP_MISMATCH = 8'd1,
                     K_WRONG_TAG    = 8'd2,
                     K_DUP_WRITE    = 8'd3,
                     K_MISSING_WRITE= 8'd4,
                     K_EARLY_DONE   = 8'd5,
                     K_EARLY_HIST   = 8'd6,
                     K_INVALID_STATE= 8'd7;

    reg [15:0] exp_mem [0:511];
    reg [511:0] written;
    reg [7:0] hist_bits;
    reg hist_qb_arr [0:7];
    reg [1:0] hist_f_arr [0:7];

    integer i, j;
    integer idx;
    reg [10:0] a;
    reg [15:0] d;
    reg [5:0] slot;
    reg exp_qb;
    reg [1:0] exp_f;
    reg [2:0] exp_row;
    reg tag_bad;
    reg dup_bad;
    reg [15:0] tmp_addr;
    reg [15:0] tmp_word;
    integer wc;
    integer dup_this;

    task fail;
        input [7:0] kind;
        input [15:0] addr;
        input [31:0] e;
        input [31:0] act;
        begin
            if (!err_valid) begin
                err_valid = 1'b1;
                err_kind = kind;
                err_cycle = cycle;
                err_addr = addr;
                err_exp = e;
                err_actual = act;
            end
        end
    endtask

    always @(posedge clk) begin
        if (!rst_n || clear) begin
            err_valid = 1'b0; err_kind = 8'd0; err_cycle = 32'd0;
            err_addr = 16'd0; err_exp = 32'd0; err_actual = 32'd0;
            written = 512'd0; written_count = 16'd0; beat_count = 16'd0;
            hist_bits = 8'd0; legal_done_seen = 1'b0;
            for (i = 0; i < 8; i = i + 1) begin
                hist_qb_arr[i] = 1'b0; hist_f_arr[i] = 2'd0;
            end
        end else begin
            if (exp_we)
                exp_mem[exp_waddr] = exp_wdata;

            if (active && !err_valid) begin
                // 7) Invalid FSM state outside the 21 defined core states.
                if (state > 5'd20)
                    fail(K_INVALID_STATE, {11'd0, state}, 32'd0, {27'd0, state});

                // 1) Expected-word comparison, 2) tag sequence, 3) duplicate.
                if (!err_valid && wr_valid) begin
                    slot = beat_count[5:0];
                    if (beat_count < 16'd32) begin
                        exp_qb = 1'b0;
                        exp_f = slot[4:3];
                        exp_row = slot[2:0];
                    end else begin
                        exp_qb = 1'b1;
                        exp_f = slot[4:3];
                        exp_row = slot[2:0];
                    end
                    if (wr_tag_qb !== exp_qb || wr_tag_f !== exp_f || wr_tag_row !== exp_row)
                        fail(K_WRONG_TAG, {13'd0, wr_tag_row},
                             {24'd0, exp_qb, exp_f, exp_row},
                             {24'd0, wr_tag_qb, wr_tag_f, wr_tag_row});
                    dup_this = 0;
                    wc = written_count;
                    for (j = 0; j < 8; j = j + 1) begin
                        if (!err_valid && wr_en[j]) begin
                            a = wr_addr[j*11 +: 11];
                            d = wr_data[j*16 +: 16];
                            tmp_addr = {5'd0, a};
                            if (a < out_base || a >= out_base + 11'd512) begin
                                // Out-of-region write is treated as a wrong tag/address fault.
                                fail(K_WRONG_TAG, tmp_addr, {21'd0, out_base}, {16'd0, tmp_addr});
                            end else begin
                                idx = a - out_base;
                                if (!dup_this && (written[idx] ||
                                    (j > 0 && (wr_addr[0 +: 11] == a)))) begin
                                    dup_this = 1;
                                    fail(K_DUP_WRITE, tmp_addr, 32'd0, 32'd1);
                                end else if (!written[idx]) begin
                                    written[idx] = 1'b1;
                                    wc = wc + 1;
                                    tmp_word = exp_mem[idx];
                                    if (d !== tmp_word)
                                        fail(K_EXP_MISMATCH, tmp_addr,
                                             {16'd0, tmp_word}, {16'd0, d});
                                end
                            end
                        end
                    end
                    written_count = wc[15:0];
                    beat_count = beat_count + 16'd1;
                end

                // 4/5) Completion timing: early done vs missing write.
                if (!err_valid && done) begin
                    if (beat_count < 16'd64)
                        fail(K_EARLY_DONE, 16'd0, {16'd0, 16'd64}, {16'd0, beat_count});
                    else if (written_count < 16'd512)
                        fail(K_MISSING_WRITE, {7'd0, 9'd0}, {16'd0, 16'd512},
                             {16'd0, written_count});
                    else if (busy !== 1'b0)
                        fail(K_EARLY_DONE, 16'd1, 32'd0, {31'd0, busy});
                    else
                        legal_done_seen = 1'b1;
                end

                // 6) PV1 must only consume an already committed matching history row.
                if (hist_wr_valid) begin
                    hist_bits[hist_wr_row] = 1'b1;
                    hist_qb_arr[hist_wr_row] = hist_wr_qb;
                    hist_f_arr[hist_wr_row] = hist_wr_f;
                end
                if (!err_valid && pv_valid && pv_ready && pv_kb) begin
                    if (!hist_bits[pv_row] || hist_qb_arr[pv_row] !== pv_qb ||
                        hist_f_arr[pv_row] !== pv_f)
                        fail(K_EARLY_HIST, {13'd0, pv_row}, {24'd0, pv_qb, pv_f, pv_row},
                             {24'd0, hist_qb_arr[pv_row], hist_f_arr[pv_row], hist_bits[pv_row]});
                    else
                        hist_bits[pv_row] = 1'b0;
                end
            end
        end
    end
endmodule
