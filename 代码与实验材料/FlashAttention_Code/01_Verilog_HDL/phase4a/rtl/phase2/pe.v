`timescale 1ns/1ps
// Phase-2 processing element: unsigned 16x16 multiply, 37-bit accumulate,
// registered A (right) and B (down) pass-through with valid bits.
module pe (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,
    input  wire        advance,
    input  wire        a_in_valid,
    input  wire [15:0] a_in_data,
    input  wire        b_in_valid,
    input  wire [15:0] b_in_data,
    output reg         a_out_valid,
    output reg  [15:0] a_out_data,
    output reg         b_out_valid,
    output reg  [15:0] b_out_data,
    output reg  [36:0] c_out,
    output reg  [5:0]  dbg_mac_count
);
    wire [31:0] prod = a_in_data * b_in_data;
    wire        take = advance && a_in_valid && b_in_valid;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            a_out_valid <= 1'b0;
            a_out_data  <= 16'd0;
            b_out_valid <= 1'b0;
            b_out_data  <= 16'd0;
            c_out       <= 37'd0;
            dbg_mac_count <= 6'd0;
        end else if (clear) begin
            a_out_valid <= 1'b0;
            a_out_data  <= 16'd0;
            b_out_valid <= 1'b0;
            b_out_data  <= 16'd0;
            c_out       <= 37'd0;
            dbg_mac_count <= 6'd0;
        end else if (advance) begin
            a_out_valid <= a_in_valid;
            a_out_data  <= a_in_data;
            b_out_valid <= b_in_valid;
            b_out_data  <= b_in_data;
            if (a_in_valid && b_in_valid) begin
                c_out <= c_out + {5'b00000, prod};
                dbg_mac_count <= dbg_mac_count + 6'd1;
            end
        end
    end
endmodule
