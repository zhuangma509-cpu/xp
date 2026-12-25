`timescale 1ns/1ps
// Fixed input skew delay line (DEPTH >= 1), frozen when advance=0.
module delay_pipe #(
    parameter DEPTH = 1
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,
    input  wire        advance,
    input  wire        in_valid,
    input  wire [15:0] in_data,
    output wire        out_valid,
    output wire [15:0] out_data
);
    reg [DEPTH-1:0] vpipe;
    reg [15:0]       dpipe [0:DEPTH-1];
    integer idx;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            vpipe <= {DEPTH{1'b0}};
            for (idx = 0; idx < DEPTH; idx = idx + 1)
                dpipe[idx] <= 16'd0;
        end else if (clear) begin
            vpipe <= {DEPTH{1'b0}};
        end else if (advance) begin
            vpipe[0] <= in_valid;
            dpipe[0] <= in_data;
            for (idx = 1; idx < DEPTH; idx = idx + 1) begin
                vpipe[idx] <= vpipe[idx-1];
                dpipe[idx] <= dpipe[idx-1];
            end
        end
    end
    assign out_valid = vpipe[DEPTH-1];
    assign out_data  = dpipe[DEPTH-1];
endmodule
