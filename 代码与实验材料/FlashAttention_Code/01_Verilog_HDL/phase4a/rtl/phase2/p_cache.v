`timescale 1ns/1ps
// Phase-2 P cache: 8x8x16 register array with row write and column read.
// States: 0 IDLE, 1 FILL, 2 READY, 3 READING.
// Tag is {q_id, kv_id}; rows must all be written before READY is visible.
module p_cache (
    input  wire         clk,
    input  wire         rst_n,

    // fill start handshake
    input  wire         fill_start_valid,
    output wire         fill_start_ready,
    input  wire [1:0]   fill_tag,

    // row write: col j at [j*16 +: 16]
    input  wire         wr_valid,
    output wire         wr_ready,
    input  wire [2:0]   wr_row,
    input  wire [127:0] wr_data,

    // consume acquire / release
    input  wire         use_valid,
    output wire         use_ready,
    input  wire [1:0]   use_tag,
    input  wire         rel_valid,
    output wire         rel_ready,
    input  wire [1:0]   rel_tag,

    // column read: row i at [i*16 +: 16]
    input  wire         rd_req,
    input  wire [2:0]   rd_col,
    input  wire [1:0]   rd_tag,
    output wire [127:0] rd_data,
    output wire         rd_ok,

    // status
    output wire [1:0]   p_state,
    output wire [1:0]   p_tag,
    output wire [7:0]   p_row_valid,
    output wire [7:0]   dbg_wr_count,
    output wire [7:0]   dbg_fill_count,
    output wire [15:0]  dbg_use_count,
    output wire [15:0]  dbg_rel_count,
    output wire [15:0]  dbg_rd_count,

    // sticky protocol error record
    output reg          err_valid,
    output reg  [4:0]   err_code,
    output reg  [1:0]   err_tag,
    output reg  [2:0]   err_row,
    output reg  [7:0]   err_count,
    input  wire         err_clear
);
    localparam [1:0] PS_IDLE = 2'd0, PS_FILL = 2'd1,
                     PS_READY = 2'd2, PS_READING = 2'd3;
    localparam [4:0] C_NONE = 5'd0,
                     C_FILL_BUSY = 5'd1,
                     C_WR_NOT_FILL = 5'd2,
                     C_WR_DUP_ROW = 5'd3,
                     C_USE_NOT_READY = 5'd4,
                     C_USE_TAG = 5'd5,
                     C_USE_ALREADY = 5'd6,
                     C_REL_NOT_READING = 5'd7,
                     C_REL_TAG = 5'd8,
                     C_RD_NOT_READING = 5'd9,
                     C_RD_TAG = 5'd10;

    reg [1:0]  state_r;
    reg [1:0]  tag_r;
    reg [7:0]  row_valid_r;
    reg [15:0] p_mem [0:63];
    reg [7:0]  wr_count;
    reg [7:0]  fill_count;
    reg [15:0] use_count;
    reg [15:0] rel_count;
    reg [15:0] rd_count;

    assign fill_start_ready = (state_r == PS_IDLE);
    assign wr_ready = (state_r == PS_FILL) && !row_valid_r[wr_row];
    assign use_ready = (state_r == PS_READY) && (tag_r == use_tag);
    assign rel_ready = (state_r == PS_READING) && (tag_r == rel_tag);
    assign rd_ok = (state_r == PS_READING) && (tag_r == rd_tag);

    integer r;
    reg [127:0] rd_data_c;
    always @* begin
        rd_data_c = 128'd0;
        for (r = 0; r < 8; r = r + 1)
            rd_data_c[r*16 +: 16] = p_mem[r*8 + {rd_col[2:0]}];
    end
    assign rd_data = (rd_req && rd_ok) ? rd_data_c : 128'd0;

    assign p_state = state_r;
    assign p_tag = tag_r;
    assign p_row_valid = row_valid_r;
    assign dbg_wr_count = wr_count;
    assign dbg_fill_count = fill_count;
    assign dbg_use_count = use_count;
    assign dbg_rel_count = rel_count;
    assign dbg_rd_count = rd_count;

    reg [4:0] ev_code;
    reg [1:0] ev_tag;
    reg [2:0] ev_row;
    always @* begin
        ev_code = C_NONE;
        ev_tag = 2'd0;
        ev_row = 3'd0;
        if (fill_start_valid && !fill_start_ready) begin
            ev_code = C_FILL_BUSY; ev_tag = fill_tag;
        end else if (wr_valid && (state_r != PS_FILL)) begin
            ev_code = C_WR_NOT_FILL; ev_tag = tag_r; ev_row = wr_row;
        end else if (wr_valid && (state_r == PS_FILL) && row_valid_r[wr_row]) begin
            ev_code = C_WR_DUP_ROW; ev_tag = tag_r; ev_row = wr_row;
        end else if (use_valid && ((state_r == PS_IDLE) || (state_r == PS_FILL))) begin
            ev_code = C_USE_NOT_READY; ev_tag = use_tag;
        end else if (use_valid && (state_r == PS_READY) && (tag_r != use_tag)) begin
            ev_code = C_USE_TAG; ev_tag = use_tag;
        end else if (use_valid && (state_r == PS_READING)) begin
            ev_code = (tag_r == use_tag) ? C_USE_ALREADY : C_USE_TAG; ev_tag = use_tag;
        end else if (rel_valid && (state_r != PS_READING)) begin
            ev_code = C_REL_NOT_READING; ev_tag = rel_tag;
        end else if (rel_valid && (state_r == PS_READING) && (tag_r != rel_tag)) begin
            ev_code = C_REL_TAG; ev_tag = rel_tag;
        end else if (rd_req && (state_r != PS_READING)) begin
            ev_code = C_RD_NOT_READING; ev_tag = rd_tag; ev_row = rd_col;
        end else if (rd_req && (state_r == PS_READING) && (tag_r != rd_tag)) begin
            ev_code = C_RD_TAG; ev_tag = rd_tag; ev_row = rd_col;
        end
    end

    integer col;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state_r <= PS_IDLE;
            tag_r <= 2'd0;
            row_valid_r <= 8'd0;
            wr_count <= 8'd0;
            fill_count <= 8'd0;
            use_count <= 16'd0;
            rel_count <= 16'd0;
            rd_count <= 16'd0;
            err_valid <= 1'b0;
            err_code <= C_NONE;
            err_tag <= 2'd0;
            err_row <= 3'd0;
            err_count <= 8'd0;
        end else begin
            if (err_clear) begin
                err_valid <= 1'b0;
                err_code <= C_NONE;
                err_tag <= 2'd0;
                err_row <= 3'd0;
                err_count <= 8'd0;
            end else if (ev_code != C_NONE) begin
                if (!err_valid) begin
                    err_valid <= 1'b1;
                    err_code <= ev_code;
                    err_tag <= ev_tag;
                    err_row <= ev_row;
                end
                err_count <= err_count + 8'd1;
            end

            if (fill_start_valid && fill_start_ready) begin
                state_r <= PS_FILL;
                tag_r <= fill_tag;
                row_valid_r <= 8'd0;
                fill_count <= fill_count + 8'd1;
            end

            if (wr_valid && wr_ready) begin
                for (col = 0; col < 8; col = col + 1)
                    p_mem[{wr_row, 3'b000} + col] <= wr_data[col*16 +: 16];
                row_valid_r[wr_row] <= 1'b1;
                wr_count <= wr_count + 8'd1;
                if ((row_valid_r | (8'h01 << wr_row)) == 8'hff)
                    state_r <= PS_READY;
            end

            if (use_valid && use_ready) begin
                state_r <= PS_READING;
                use_count <= use_count + 16'd1;
            end

            if (rel_valid && rel_ready) begin
                state_r <= PS_IDLE;
                row_valid_r <= 8'd0;
                tag_r <= 2'd0;
                rel_count <= rel_count + 16'd1;
            end

            if (rd_req && rd_ok)
                rd_count <= rd_count + 16'd1;
        end
    end
endmodule
