`timescale 1ns/1ps
// Phase-3 inverse unit: 21-step restoring division floor(2^36 / D).
// Input start/d is sampled when start_ready is high; output q is held with
// out_valid until out_ready.  A new start may be accepted on the same edge
// that the old result is consumed.
module p3_inv_unit (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        start,
    output wire        start_ready,
    input  wire [20:0] d_in,
    input  wire        tag_qb_in,
    input  wire [2:0]  tag_row_in,
    input  wire        out_ready,
    output reg         out_valid,
    output wire [20:0] q_out,
    output reg         tag_qb_out,
    output reg  [2:0]  tag_row_out,
    output wire        busy,
    output reg  [4:0]  steps_left
);
    reg        running;
    reg [40:0] remn;
    reg [40:0] trial;
    reg [20:0] q_r;

    wire take = (remn >= trial);

    assign start_ready = !running && (!out_valid || out_ready);
    assign busy = running || out_valid;
    assign q_out = q_r; // updated together with out_valid on the final step

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            running <= 1'b0;
            remn <= 41'd0;
            trial <= 41'd0;
            q_r <= 21'd0;
            out_valid <= 1'b0;
            tag_qb_out <= 1'b0;
            tag_row_out <= 3'd0;
            steps_left <= 5'd0;
        end else begin
            if (out_valid && out_ready)
                out_valid <= 1'b0;

            if (start && start_ready) begin
                running <= 1'b1;
                remn <= 41'h1000000000;     // 2^36
                trial <= {d_in, 20'b0};
                q_r <= 21'd0;
                tag_qb_out <= tag_qb_in;
                tag_row_out <= tag_row_in;
                steps_left <= 5'd21;
            end else if (running) begin
                q_r <= {q_r[19:0], take};
                if (take)
                    remn <= remn - trial;
                trial <= trial >> 1;
                steps_left <= steps_left - 5'd1;
                if (steps_left == 5'd1) begin
                    running <= 1'b0;
                    out_valid <= 1'b1;
                end
            end
        end
    end
endmodule
