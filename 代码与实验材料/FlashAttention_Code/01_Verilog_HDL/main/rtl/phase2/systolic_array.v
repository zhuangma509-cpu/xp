`timescale 1ns/1ps
// Phase-2 shared 8x8 output-stationary systolic array (QK and PV reuse it).
// Rows i are delayed by i cycles on the left, columns j by j cycles on top.
// Input beat h reaches PE(i,j) at relative cycle h+i+j (zero stall).
// After K real inputs (K=32 QK, K=8 PV) 14 drain advances are always executed.
module systolic_array (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         pause,        // freezes WAIT_FIRST/RUN only (compute)
    // command
    input  wire         cmd_valid,
    output wire         cmd_ready,
    input  wire         cmd_op,       // 0=QK, 1=PV
    input  wire         cmd_q_id,
    input  wire         cmd_kv_id,
    input  wire [1:0]   cmd_f,
    // shared input beat
    input  wire         in_valid,
    output wire         in_ready,
    input  wire [127:0] in_a_vec,     // lane i at [i*16 +: 16]
    input  wire [127:0] in_b_vec,
    // 8-row result export
    output wire         row_valid,
    input  wire         row_ready,
    output reg  [2:0]   row_index,
    output wire [295:0] row_data,     // lane j at [j*37 +: 37]
    output wire         out_op,
    output wire         out_q_id,
    output wire         out_kv_id,
    output wire [1:0]   out_f,
    output wire         busy,
    output wire [15:0]  dbg_run_cycles,
    output wire [5:0]   dbg_inputs_accepted,
    output wire [383:0] dbg_mac_counts
);
    localparam S_IDLE = 2'd0, S_WAIT = 2'd1, S_RUN = 2'd2, S_OUT = 2'd3;
    reg [1:0] state;
    reg       op_r, q_r, kv_r;
    reg [1:0] f_r;
    reg [5:0] accepted;
    reg       draining;
    reg [3:0] drain_cnt;
    reg [15:0] run_cycles;

    wire [5:0] k_total = op_r ? 6'd8 : 6'd32;
    assign cmd_ready = (state == S_IDLE);
    assign busy = (state != S_IDLE);
    wire cmd_fire = cmd_valid && cmd_ready;

    wire in_ready_wait = (state == S_WAIT) && !pause;
    wire in_ready_run  = (state == S_RUN) && !pause && (accepted < k_total);
    assign in_ready = in_ready_wait || in_ready_run;
    wire in_fire = in_valid && in_ready;

    wire first_fire = (state == S_WAIT) && in_fire;
    wire run_step   = (state == S_RUN) && !pause;
    wire advance    = first_fire || run_step;
    wire clear_pipe = cmd_fire;

    wire [6:0] next_accepted = {1'b0, accepted} + 7'd1;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= S_IDLE;
            op_r <= 1'b0; q_r <= 1'b0; kv_r <= 1'b0; f_r <= 2'd0;
            accepted <= 6'd0;
            draining <= 1'b0;
            drain_cnt <= 4'd0;
            run_cycles <= 16'd0;
            row_index <= 3'd0;
        end else begin
            case (state)
                S_IDLE: begin
                    accepted <= 6'd0;
                    draining <= 1'b0;
                    drain_cnt <= 4'd0;
                    run_cycles <= 16'd0;
                    row_index <= 3'd0;
                    if (cmd_fire) begin
                        op_r <= cmd_op; q_r <= cmd_q_id; kv_r <= cmd_kv_id; f_r <= cmd_f;
                        state <= S_WAIT;
                    end
                end
                S_WAIT: begin
                    if (in_fire) begin
                        state <= S_RUN;
                        accepted <= 6'd1;
                        run_cycles <= 16'd1;
                        draining <= (k_total == 6'd1);
                        drain_cnt <= 4'd0;
                    end
                end
                S_RUN: begin
                    if (!pause) begin
                        run_cycles <= run_cycles + 16'd1;
                        if (in_fire) begin
                            accepted <= next_accepted[5:0];
                            if (next_accepted == {1'b0, k_total}) begin
                                draining <= 1'b1;
                                drain_cnt <= 4'd0;
                            end
                        end else if (draining) begin
                            if (drain_cnt == 4'd13) begin
                                state <= S_OUT;
                                row_index <= 3'd0;
                                draining <= 1'b0;
                                drain_cnt <= 4'd0;
                            end else begin
                                drain_cnt <= drain_cnt + 4'd1;
                            end
                        end
                    end
                end
                S_OUT: begin
                    if (row_valid && row_ready) begin
                        if (row_index == 3'd7) begin
                            state <= S_IDLE;
                            row_index <= 3'd0;
                        end else begin
                            row_index <= row_index + 3'd1;
                        end
                    end
                end
            endcase
        end
    end

    // Per-row / per-column input skew pipelines (row 0 / col 0 direct).
    wire [7:0]  row_v;
    wire [127:0] row_d;
    wire [7:0]  col_v;
    wire [127:0] col_d;
    genvar gi, gj;
    generate
        for (gi = 0; gi < 8; gi = gi + 1) begin : g_skew_row
            if (gi == 0) begin : direct
                assign row_v[0] = in_fire;
                assign row_d[0 +: 16] = in_a_vec[0 +: 16];
            end else begin : pipe
                delay_pipe #(.DEPTH(gi)) u_row_pipe (
                    .clk(clk), .rst_n(rst_n), .clear(clear_pipe), .advance(advance),
                    .in_valid(in_fire), .in_data(in_a_vec[gi*16 +: 16]),
                    .out_valid(row_v[gi]), .out_data(row_d[gi*16 +: 16])
                );
            end
        end
        for (gj = 0; gj < 8; gj = gj + 1) begin : g_skew_col
            if (gj == 0) begin : direct
                assign col_v[0] = in_fire;
                assign col_d[0 +: 16] = in_b_vec[0 +: 16];
            end else begin : pipe
                delay_pipe #(.DEPTH(gj)) u_col_pipe (
                    .clk(clk), .rst_n(rst_n), .clear(clear_pipe), .advance(advance),
                    .in_valid(in_fire), .in_data(in_b_vec[gj*16 +: 16]),
                    .out_valid(col_v[gj]), .out_data(col_d[gj*16 +: 16])
                );
            end
        end
    endgenerate

    // 8x8 PE grid wires: flattened index idx = i*8+j.
    wire [63:0]  a_v_bus;
    wire [63:0]  b_v_bus;
    wire [1023:0] a_d_bus;
    wire [1023:0] b_d_bus;
    wire [2367:0] c_bus;
    wire [383:0] mac_counts_bus;

    genvar i, j;
    generate
        for (i = 0; i < 8; i = i + 1) begin : g_row
            for (j = 0; j < 8; j = j + 1) begin : g_col
                localparam integer IDX = i * 8 + j;
                wire a_v_in, b_v_in;
                wire [15:0] a_d_in, b_d_in;
                if (j == 0) begin : a_west_edge
                    assign a_v_in = row_v[i];
                    assign a_d_in = row_d[i*16 +: 16];
                end else begin : a_from_left
                    assign a_v_in = a_v_bus[i*8 + (j-1)];
                    assign a_d_in = a_d_bus[(i*8 + (j-1))*16 +: 16];
                end
                if (i == 0) begin : b_north_edge
                    assign b_v_in = col_v[j];
                    assign b_d_in = col_d[j*16 +: 16];
                end else begin : b_from_up
                    assign b_v_in = b_v_bus[(i-1)*8 + j];
                    assign b_d_in = b_d_bus[((i-1)*8 + j)*16 +: 16];
                end
                pe u_pe (
                    .clk(clk), .rst_n(rst_n), .clear(clear_pipe), .advance(advance),
                    .a_in_valid(a_v_in), .a_in_data(a_d_in),
                    .b_in_valid(b_v_in), .b_in_data(b_d_in),
                    .a_out_valid(a_v_bus[IDX]), .a_out_data(a_d_bus[IDX*16 +: 16]),
                    .b_out_valid(b_v_bus[IDX]), .b_out_data(b_d_bus[IDX*16 +: 16]),
                    .c_out(c_bus[IDX*37 +: 37]),
                    .dbg_mac_count(mac_counts_bus[IDX*6 +: 6])
                );
            end
        end
    endgenerate

    assign row_valid = (state == S_OUT);
    assign out_op = op_r;
    assign out_q_id = q_r;
    assign out_kv_id = kv_r;
    assign out_f = f_r;
    assign dbg_run_cycles = run_cycles;
    assign dbg_inputs_accepted = accepted;
    assign dbg_mac_counts = mac_counts_bus;

    reg [295:0] row_data_r;
    integer k;
    always @* begin
        row_data_r = 296'd0;
        case (row_index)
            3'd0: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(0*8+k)*37 +: 37];
            3'd1: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(1*8+k)*37 +: 37];
            3'd2: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(2*8+k)*37 +: 37];
            3'd3: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(3*8+k)*37 +: 37];
            3'd4: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(4*8+k)*37 +: 37];
            3'd5: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(5*8+k)*37 +: 37];
            3'd6: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(6*8+k)*37 +: 37];
            3'd7: for (k = 0; k < 8; k = k + 1) row_data_r[k*37 +: 37] = c_bus[(7*8+k)*37 +: 37];
        endcase
    end
    assign row_data = row_data_r;
endmodule
