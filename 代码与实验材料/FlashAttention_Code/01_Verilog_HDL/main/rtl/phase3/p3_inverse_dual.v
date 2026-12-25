`timescale 1ns/1ps
// Phase-3 dual inverse controller: even rows 0,2,4,6 on unit A and odd
// rows 1,3,5,7 on unit B.  r_valid is a sticky per-row completion mask for
// the current transaction; r_out[row*21 +: 21] holds floor(2^36 / D[row]).
module p3_inverse_dual (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             start,
    output wire             start_ready,
    input  wire             qb_in,
    input  wire [8*21-1:0]  d_in,
    input  wire             accept_en,
    output wire             busy,
    output reg  [7:0]       r_valid,
    output reg  [8*21-1:0]  r_out,
    output reg              dbg_done_valid,
    output reg              dbg_done_qb,
    output reg  [8*21-1:0]  dbg_done_r,
    output reg  [15:0]      dbg_tx_count,
    output wire [15:0]      dbg_even_out_count,
    output wire [15:0]      dbg_odd_out_count
);
    reg        started;
    reg        qb_r;
    reg [2:0]  next_even;
    reg [2:0]  next_odd;
    reg [8*21-1:0] d_lat;

    wire even_out_valid, odd_out_valid;
    wire [20:0] even_q, odd_q;
    wire even_tag_qb, odd_tag_qb;
    wire [2:0] even_tag_row, odd_tag_row;
    wire even_busy, odd_busy;
    wire even_start_ready, odd_start_ready;
    wire [4:0] even_steps, odd_steps;

    wire [2:0] even_row = (next_even == 3'd0) ? 3'd0 :
                          (next_even == 3'd1) ? 3'd2 :
                          (next_even == 3'd2) ? 3'd4 : 3'd6;
    wire [2:0] odd_row  = (next_odd == 3'd0) ? 3'd1 :
                          (next_odd == 3'd1) ? 3'd3 :
                          (next_odd == 3'd2) ? 3'd5 : 3'd7;
    wire [20:0] even_d_in = d_lat[even_row*21 +: 21];
    wire [20:0] odd_d_in  = d_lat[odd_row*21 +: 21];

    wire even_start = started && (next_even < 3'd4) && even_start_ready;
    wire odd_start  = started && (next_odd  < 3'd4) && odd_start_ready;

    wire units_idle = !started && !even_busy && !odd_busy;
    assign start_ready = units_idle;
    assign busy = started || even_busy || odd_busy;

    p3_inv_unit u_even (
        .clk(clk), .rst_n(rst_n),
        .start(even_start), .start_ready(even_start_ready),
        .d_in(even_d_in), .tag_qb_in(qb_r), .tag_row_in(even_row),
        .out_ready(accept_en), .out_valid(even_out_valid), .q_out(even_q),
        .tag_qb_out(even_tag_qb), .tag_row_out(even_tag_row),
        .busy(even_busy), .steps_left(even_steps)
    );
    p3_inv_unit u_odd (
        .clk(clk), .rst_n(rst_n),
        .start(odd_start), .start_ready(odd_start_ready),
        .d_in(odd_d_in), .tag_qb_in(qb_r), .tag_row_in(odd_row),
        .out_ready(accept_en), .out_valid(odd_out_valid), .q_out(odd_q),
        .tag_qb_out(odd_tag_qb), .tag_row_out(odd_tag_row),
        .busy(odd_busy), .steps_left(odd_steps)
    );

    reg [15:0] even_cnt, odd_cnt;
    assign dbg_even_out_count = even_cnt;
    assign dbg_odd_out_count = odd_cnt;

    wire even_fire = even_out_valid && accept_en;
    wire odd_fire  = odd_out_valid && accept_en;

    // Next r_valid / r_out including this edge's accepted results.
    reg [7:0] r_valid_next;
    reg [8*21-1:0] r_out_next;
    always @* begin
        r_valid_next = r_valid;
        r_out_next = r_out;
        if (even_fire) begin
            r_valid_next[even_tag_row] = 1'b1;
            r_out_next[even_tag_row*21 +: 21] = even_q;
        end
        if (odd_fire) begin
            r_valid_next[odd_tag_row] = 1'b1;
            r_out_next[odd_tag_row*21 +: 21] = odd_q;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            started <= 1'b0;
            qb_r <= 1'b0;
            next_even <= 3'd0;
            next_odd <= 3'd0;
            d_lat <= {8*21{1'b0}};
            r_valid <= 8'd0;
            r_out <= {8*21{1'b0}};
            dbg_done_valid <= 1'b0;
            dbg_done_qb <= 1'b0;
            dbg_done_r <= {8*21{1'b0}};
            dbg_tx_count <= 16'd0;
            even_cnt <= 16'd0;
            odd_cnt <= 16'd0;
        end else begin
            dbg_done_valid <= 1'b0;

            if (start && start_ready) begin
                started <= 1'b1;
                qb_r <= qb_in;
                d_lat <= d_in;
                next_even <= 3'd0;
                next_odd <= 3'd0;
                r_valid <= 8'd0;
                r_out <= {8*21{1'b0}};
                dbg_tx_count <= dbg_tx_count + 16'd1;
            end

            if (even_start)
                next_even <= next_even + 3'd1;
            if (odd_start)
                next_odd <= next_odd + 3'd1;

            if (even_fire) begin
                even_cnt <= even_cnt + 16'd1;
            end
            if (odd_fire) begin
                odd_cnt <= odd_cnt + 16'd1;
            end

            if (even_fire || odd_fire) begin
                r_valid <= r_valid_next;
                r_out <= r_out_next;
                if (r_valid_next == 8'hff) begin
                    started <= 1'b0;
                    dbg_done_valid <= 1'b1;
                    dbg_done_qb <= qb_r;
                    dbg_done_r <= r_out_next;
                end
            end
        end
    end
endmodule
