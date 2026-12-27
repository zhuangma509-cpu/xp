`timescale 1ns/1ps
`default_nettype none
// QK only. Beat d presents Q[8 rows,d] and K[8 rows,d]. Each vector
// has exactly 32 accepted beats. There are 16 quantizers at the edges,
// one horizontal and one vertical hop per CE tick, and 64 native dot PEs.
// Tag sampled on the last beat is returned on each of the eight row beats.
module fp8_qk8 (
    input  wire         clk, rst_n, ce, in_valid,
    input  wire [127:0] in_a, in_b,
    input  wire [7:0]   in_tag,
    input  wire         in_first, in_last,
    output reg          out_valid,
    output reg  [7:0]   out_tag,
    output reg  [2:0]   out_row,
    output wire [303:0] out_scores
);
    wire [7:0] qv, kv;
    wire [7:0] east [0:7][0:14], south [0:7][0:14];
    // Descriptor advances beside quantization and along the 15 diagonals.
    reg [9:0] meta1, meta2;
    wire [10:0] ctl [0:14];
    assign ctl[0] = {(&qv) && (&kv),meta2};
    always @(posedge clk) if (ce) begin
        meta1 <= {in_first,in_last,in_tag};
        meta2 <= meta1;
    end

    wire [37:0] score [0:7][0:7];
    wire [7:0] tag [0:7][0:7];
    wire finish [0:7][0:7];
    genvar i,j,h;
    generate
        for (h=1; h<=14; h=h+1) begin: diag
            reg [10:0] ctrl_d;
            always @(posedge clk) begin
                if (!rst_n) ctrl_d <= 11'd0;
                else if (ce) ctrl_d <= ctl[h-1];
            end
            assign ctl[h] = ctrl_d;
        end
        for (i=0; i<8; i=i+1) begin: lane
            wire unused_qix, unused_kix; // scalar flags are not exposed at the row interface
            fp8_quant q_enc(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),
                            .in_uq(in_a[16*i+:16]),.out_fp(east[i][0]),
                            .out_valid(qv[i]),.out_inexact(unused_qix));
            fp8_quant k_enc(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(in_valid),
                            .in_uq(in_b[16*i+:16]),.out_fp(south[i][0]),
                            .out_valid(kv[i]),.out_inexact(unused_kix));
            // First i hops skew lane i. The next seven connect adjacent PEs.
            for (h=1; h<=i+7; h=h+1) begin: hop
                reg [7:0] x, y;
                always @(posedge clk) if (ce) begin
                    x <= east[i][h-1];
                    y <= south[i][h-1];
                end
                assign east[i][h] = x;
                assign south[i][h] = y;
            end
            for (j=0; j<8; j=j+1) begin: pe
                wire signed [41:0] prefix;
                wire v, last, nan;
                fp8_dot mac(
                    .clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(ctl[i+j][10]),
                    .in_a(east[i][i+j]),.in_b(south[j][i+j]),
                    .in_tag(ctl[i+j][7:0]),.in_first(ctl[i+j][9]),.in_last(ctl[i+j][8]),
                    .out_valid(v),.out_sum(prefix),.out_tag(tag[i][j]),
                    .out_last(last),.out_nan(nan)
                );
                // UQ->E4M3 results are nonnegative multiples of 2^-8
                // and at most 256. Exact Q16 output range is [0,2^37].
`ifndef SYNTHESIS
                always @(posedge clk)
                    if (rst_n && ce && v && {nan,prefix[41:40],prefix[1:0]} !== 5'd0)
                        $fatal(1, "non-exact Q16 projection at PE(%0d,%0d)", i, j);
`endif
                assign score[i][j] = prefix[39:2];
                assign finish[i][j] = v && last;
            end
        end
        // Adjacent block tails are >=32 active cycles apart. A column
        // therefore has at most one completed row per cycle. Register the
        // one-hot reduction and delay column j by 7-j additional cycles.
        for (j=0; j<8; j=j+1) begin: gather
            wire [37:0] masked [0:7];
            for (i=0; i<8; i=i+1) begin: mask
                assign masked[i] = score[i][j] & {38{finish[i][j]}};
            end
            wire [37:0] selected = masked[0] | masked[1] | masked[2] | masked[3]
                                 | masked[4] | masked[5] | masked[6] | masked[7];
            wire [37:0] pipe [0:8];
            assign pipe[0] = selected;
            for (h=1; h<=8-j; h=h+1) begin: align
                reg [37:0] data;
                always @(posedge clk) if (ce) data <= pipe[h-1];
                assign pipe[h] = data;
            end
            assign out_scores[38*j+:38] = pipe[8-j];
        end
    endgenerate

    // Column 7 reaches the row boundary last.
    integer row;
    always @(posedge clk) begin
        if (!rst_n) out_valid <= 1'b0;
        else if (ce) begin
            out_valid <= 1'b0;
            for (row=0; row<8; row=row+1)
                if (finish[row][7]) begin
                    out_valid <= 1'b1;
                    out_row <= row[2:0];
                    out_tag <= tag[row][7];
                end
        end
    end
endmodule
`default_nettype wire
