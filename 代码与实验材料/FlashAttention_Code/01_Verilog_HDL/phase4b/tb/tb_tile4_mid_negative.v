`timescale 1ns/1ps
// Midpoint-mode tile4 readback example: streams one 4x4 block and explicitly
// decodes negative 42-bit two's complement scores into decimal signed values.
module tb_tile4_mid_negative;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [31:0] q = 0, k = 0;
  wire row_valid;
  wire [2:0] row_id;
  wire [167:0] row_sum;
  wire [3:0] row_err;
  reg [63:0] imem [0:31];
  reg [41:0] expmem [0:15];
  reg [1023:0] ifile, efile, tfile;
  integer fdo, cyc, beat, errors, checks, rowcount, first_row, last_row;
  integer sched_block, sched_start, row_r, c, expidx, done, neg_count;
  reg [41:0] expsum;
  reg signed [41:0] sv;

  tile #(.N(4)) dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .q(q), .k(k),
    .row_valid(row_valid), .row_id(row_id), .row_sum(row_sum), .row_err(row_err));

  always #5 clk = ~clk;

  initial begin
    errors = 0; checks = 0; rowcount = 0; neg_count = 0;
    first_row = -1; last_row = -1; sched_block = -1; sched_start = -1; done = 0;
    if (!$value$plusargs("IN=%s", ifile)) ifile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    if (!$value$plusargs("TRACE=%s", tfile)) tfile = "";
    #1;
    $readmemh(ifile, imem);
    $readmemh(efile, expmem);
    fdo = $fopen(tfile, "w");
    if (fdo == 0) begin
      $display("FAIL tile4_mid_negative cannot open trace");
      $finish;
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    cyc = 0; beat = 0;
    in_valid = 1;
    q = imem[0][31:0];
    k = imem[0][63:32];
    while (!done) begin
      @(posedge clk);
      if (in_valid) begin
        if ((beat % 32) == 31) begin
          sched_block = beat / 32;
          sched_start = cyc + 4;
        end
        beat = beat + 1;
      end
      #1;
      if (row_valid !== 1'b0 && row_valid !== 1'b1) begin
        errors = errors + 1;
        $display("MISMATCH cyc=%0d row_valid unknown", cyc);
      end
      if (sched_block >= 0 && cyc >= sched_start && cyc < sched_start + 4) begin
        row_r = cyc - sched_start;
        if (row_valid !== 1'b1) begin
          errors = errors + 1;
          $display("MISMATCH cyc=%0d missing row_valid row=%0d", cyc, row_r);
        end else begin
          if (first_row < 0) first_row = cyc;
          last_row = cyc;
          rowcount = rowcount + 1;
          if (row_id !== row_r[2:0]) begin
            errors = errors + 1;
            $display("MISMATCH cyc=%0d row_id exp=%0d act=%0d", cyc, row_r, row_id);
          end
          if (row_err !== 4'b0) errors = errors + 1;
          for (c = 0; c < 4; c = c + 1) begin
            expidx = sched_block*16 + row_r*4 + c;
            expsum = expmem[expidx];
            sv = $signed(row_sum[42*c +: 42]);
            if (row_sum[42*c +: 42] !== expsum) begin
              errors = errors + 1;
              if (errors <= 10)
                $display("MISMATCH row=%0d col=%0d exp=%011x act=%011x", row_r, c, expsum, row_sum[42*c +: 42]);
            end
            if (row_sum[42*c +: 42] >= 42'h20000000000) begin
              neg_count = neg_count + 1;
              $display("SIGNED_READBACK row=%0d col=%0d raw42=%011x signed=%0d", row_r, c, row_sum[42*c +: 42], sv);
              $fdisplay(fdo, "SIGNED_READBACK row=%0d col=%0d raw42=%011x signed=%0d", row_r, c, row_sum[42*c +: 42], sv);
            end
            checks = checks + 1;
          end
          $fdisplay(fdo, "ROW cyc=%0d row_id=%0d row_err=%0x sums=%011x,%011x,%011x,%011x", cyc, row_id, row_err,
            row_sum[41:0], row_sum[83:42], row_sum[125:84], row_sum[167:126]);
        end
        if (row_r == 3) sched_block = -1;
      end else if (row_valid !== 1'b0) begin
        errors = errors + 1;
        if (errors <= 10) $display("MISMATCH cyc=%0d unexpected row_valid", cyc);
      end
      if (beat >= 32 && sched_block < 0 && last_row >= 0 && cyc >= last_row + 3) begin
        done = 1;
      end else begin
        @(negedge clk);
        cyc = cyc + 1;
        if (beat < 32) begin
          in_valid = 1;
          q = imem[beat][31:0];
          k = imem[beat][63:32];
        end else begin
          in_valid = 0; q = 0; k = 0;
        end
      end
    end
    $fclose(fdo);
    if (rowcount != 4 || checks != 16) errors = errors + 1;
    if (neg_count == 0) begin
      errors = errors + 1;
      $display("MISMATCH no negative score observed");
    end
    if (errors == 0 && rowcount == 4 && checks == 16 && neg_count > 0)
      $display("PASS tile4_mid_negative rows=%0d checks=%0d negative_scores=%0d first_row_edge=%0d last_row_edge=%0d errors=0", rowcount, checks, neg_count, first_row, last_row);
    else
      $display("FAIL tile4_mid_negative rows=%0d checks=%0d negative_scores=%0d errors=%0d", rowcount, checks, neg_count, errors);
    $finish;
  end
endmodule
