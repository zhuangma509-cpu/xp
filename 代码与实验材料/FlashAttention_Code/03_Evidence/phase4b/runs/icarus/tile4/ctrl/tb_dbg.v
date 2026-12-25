`timescale 1ns/1ps
`ifndef TILEN
 `define TILEN 4
`endif
module tb_tile_ctrl;
  localparam integer N = `TILEN;
  localparam integer RINJ = 1;
  localparam integer CINJ = 2;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [8*N-1:0] q = 0;
  reg [8*N-1:0] k = 0;
  wire row_valid;
  wire [2:0] row_id;
  wire [42*N-1:0] row_sum;
  wire [N-1:0] row_err;
  reg signed [63:0] exp_col [0:N-1];
  integer errors, edges, rows_checked, j, c;
  reg [7:0] exp_err_mask;

  tile #(.N(N)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .q(q), .k(k),
    .row_valid(row_valid), .row_id(row_id), .row_sum(row_sum), .row_err(row_err));

  always #5 clk = ~clk;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 25)
        $display("MISMATCH N=%0d tile_ctrl_edge=%0d %0s row_valid=%b row_id=%0d row_err=%b",
          N, edges, why, row_valid, row_id, row_err);
    end
  endtask

  task step(input v, input [8*N-1:0] qw, input [8*N-1:0] kw);
    begin
      @(negedge clk);
      in_valid = v; q = qw; k = kw;
      @(posedge clk);
      #1;
      edges = edges + 1;
      if (row_valid !== 1'b0 && row_valid !== 1'b1) bad("row_valid X/Z");
    end
  endtask

  task expect_idle;
    begin
      if (row_valid !== 1'b0) bad("unexpected row_valid");
    end
  endtask

  task fill_cols(input signed [63:0] v);
    begin
      for (c = 0; c < N; c = c + 1) exp_col[c] = v;
    end
  endtask

  task expect_row(input [2:0] rid, input [N-1:0] emask);
    begin
      if (row_valid !== 1'b1) bad("missing row_valid");
      else begin
        if (row_id !== rid) bad("row_id mismatch");
        if (row_err !== emask) bad("row_err mismatch");
        if ((^row_sum) === 1'bx) bad("row_sum X/Z while valid");
        if ((^row_err) === 1'bx) bad("row_err X/Z while valid");
        for (c = 0; c < N; c = c + 1) begin
          if (row_sum[42*c +: 42] !== exp_col[c][41:0]) begin
            bad("row_sum column mismatch");
            if (errors <= 25) $display("  col=%0d exp=%011x act=%011x", c, exp_col[c][41:0], row_sum[42*c +: 42]);
          end
        end
        rows_checked = rows_checked + 1;
      end
    end
  endtask

  task drive_idle_count(input integer ncyc);
    integer z;
    begin
      for (z = 0; z < ncyc; z = z + 1) begin
        step(0, {8*N{1'b0}}, {8*N{1'b0}});
        expect_idle;
      end
    end
  endtask

  task send_block_direct(input [8*N-1:0] qw, input [8*N-1:0] kw,
                         input integer inj_pos, input [8*N-1:0] qi, input [8*N-1:0] ki);
    integer z;
    begin
      for (z = 0; z < 32; z = z + 1) begin
        if (z == inj_pos) step(1, qi, ki);
        else step(1, qw, kw);
        expect_idle;
      end
    end
  endtask

  task drain_rows_uniform(input [7:0] emask, input signed [63:0] val);
    integer r;
    begin
      step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
      step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
      step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
      fill_cols(val);
      for (r = 0; r < N; r = r + 1) begin
        if (r == 0) step(0, {8*N{1'b0}}, {8*N{1'b0}});
        else step(0, {8*N{1'b0}}, {8*N{1'b0}});
        expect_row(r[2:0], emask);
      end
      step(0, {8*N{1'b0}}, {8*N{1'b0}});
      expect_idle;
    end
  endtask

  reg [8*N-1:0] q08, k08, q10, qnan, knan;
  initial begin
    errors = 0; edges = 0; rows_checked = 0;
    q08 = {N{8'h08}};
    k08 = {N{8'h08}};
    q10 = {N{8'h10}};
    qnan = q08; qnan[8*RINJ +: 8] = 8'h7F;
    knan = k08; knan[8*CINJ +: 8] = 8'h7F;
    $display("DBG N=%0d qnan=%h knan=%h", N, qnan, knan);
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;

    // 1) two back-to-back blocks; N=4 or 8 rows each, row ids 0..N-1 consecutive.
    for (j = 0; j < 32; j = j + 1) begin
      step(1, q08, k08);
      expect_idle;
    end
    // Block 1 begins immediately; block 0 rows appear during beats j=3..3+N-1.
    for (j = 0; j < 32; j = j + 1) begin
      step(1, q08, k08);
      if (j >= 3 && j < 3 + N) begin
        fill_cols(64'sd2048);
        expect_row((j - 3), {N{1'b0}});
      end else expect_idle;
    end
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    for (j = 0; j < N; j = j + 1) begin
      step(0, {8*N{1'b0}}, {8*N{1'b0}});
      fill_cols(64'sd2048);
      expect_row(j[2:0], {N{1'b0}});
    end
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;

    // 2) single Q row injects NaN at one feature beat: only that row errors, all columns
    send_block_direct(q08, k08, 7, qnan, k08);
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    for (j = 0; j < N; j = j + 1) begin
      step(0, {8*N{1'b0}}, {8*N{1'b0}});
      if (j == RINJ) begin
        fill_cols(64'sd0);
        expect_row(j[2:0], {N{1'b1}});
      end else begin
        fill_cols(64'sd2048);
        expect_row(j[2:0], {N{1'b0}});
      end
    end
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;

    // 3) single K column injects NaN: each row reports only that column bit, col sum=0
    send_block_direct(q08, k08, 13, q08, knan);
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    for (j = 0; j < N; j = j + 1) begin
      step(0, {8*N{1'b0}}, {8*N{1'b0}});
      fill_cols(64'sd2048);
      exp_col[CINJ] = 64'sd0;
      expect_row(j[2:0], ({{(N-1){1'b0}}, 1'b1} << CINJ));
    end
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;

    // 4) normal block after error block recovers fully
    send_block_direct(q10, k08, -1, q10, k08);
    drain_rows_uniform({N{1'b0}}, 64'sd4096);

    // 5) reset during readback after row 0: remaining in-flight rows must be discarded,
    //    and a restarted block emits rows 0..N-1 again.
    send_block_direct(q08, k08, -1, q08, k08);
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}});
    fill_cols(64'sd2048);
    expect_row(3'd0, {N{1'b0}}); // first row observed, then reset mid-readback
    @(negedge clk);
    rst_n = 0; in_valid = 0; q = 0; k = 0;
    @(posedge clk); #1;
    edges = edges + 1;
    if (row_valid !== 1'b0 || row_id !== 3'd0 || row_err !== {N{1'b0}} || row_sum !== {42*N{1'b0}})
      bad("reset did not clear tile outputs");
    @(posedge clk); #1;
    edges = edges + 1;
    if (row_valid !== 1'b0) bad("row appeared during reset");
    @(negedge clk);
    rst_n = 1;
    // check first edge after reset release, then idle guarded edges
    @(posedge clk); #1; edges = edges + 1;
    if (row_valid !== 1'b0) bad("stale row immediately after reset release");
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    // restarted first block
    send_block_direct(q10, k08, -1, q10, k08);
    drain_rows_uniform({N{1'b0}}, 64'sd4096);

    // 6) reset with partially accepted block, then clean restart
    for (j = 0; j < 16; j = j + 1) begin
      step(1, q08, k08); expect_idle;
    end
    @(negedge clk);
    rst_n = 0; in_valid = 1; q = q08; k = k08;
    @(posedge clk); #1; edges = edges + 1;
    if (row_valid !== 1'b0) bad("output during partial-input reset");
    @(negedge clk); rst_n = 1; in_valid = 0; q = 0; k = 0;
    @(posedge clk); #1; edges = edges + 1;
    if (row_valid !== 1'b0) bad("stale row immediately after partial reset release");
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    step(0, {8*N{1'b0}}, {8*N{1'b0}}); expect_idle;
    send_block_direct(q08, k08, -1, q08, k08);
    drain_rows_uniform({N{1'b0}}, 64'sd2048);

    if (errors == 0)
      $display("PASS tile_ctrl N=%0d rows_checked=%0d edges=%0d errors=0", N, rows_checked, edges);
    else
      $display("FAIL tile_ctrl N=%0d rows_checked=%0d edges=%0d errors=%0d", N, rows_checked, edges, errors);
    $finish;
  end
endmodule
