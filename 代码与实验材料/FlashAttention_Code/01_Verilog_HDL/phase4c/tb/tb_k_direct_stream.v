`timescale 1ns/1ps
`ifndef MAXB
 `define MAXB 25600
`endif
module tb_k_direct_stream;
  localparam integer MAXBEATS = `MAXB;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  wire in_ready;
  reg [63:0] in_word = 0;
  wire out_valid;
  wire [31:0] out_word;

  k_direct4 dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .in_ready(in_ready),
                .in_word(in_word), .out_valid(out_valid), .out_word(out_word));

  reg [63:0] imem [0:MAXBEATS-1];
  reg [31:0] emem [0:MAXBEATS-1];
  reg [1023:0] in_file, exp_file, out_file;
  integer edges, errors, out_count, first_in, last_in, first_out, last_out, started;
  integer idx, wait_cycles, j, fdo, beats;

  always #5 clk = ~clk;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 20)
        $display("MISMATCH k_direct_stream edge=%0d out_count=%0d %0s in_ready=%b out_valid=%b out_word=%08x",
          edges, out_count, why, in_ready, out_valid, out_word);
    end
  endtask

  task handle_output;
    begin
      if ((out_valid !== 1'b0) && (out_valid !== 1'b1))
        bad("out_valid X/Z");
      if (out_valid === 1'b1) begin
        if (!started) begin
          started = 1;
          first_out = edges;
        end
        if (out_count >= beats) begin
          bad("extra output beyond expected beats");
        end else begin
          if ((^out_word) === 1'bx) bad("out_word X/Z during valid");
          if (out_word !== emem[out_count]) begin
            bad("out_word mismatch");
            if (errors <= 20)
              $display("  beat=%0d exp=%08x actual=%08x", out_count, emem[out_count], out_word);
          end
          $fwrite(fdo, "%0d %0d %08x\n", out_count, edges, out_word);
          out_count = out_count + 1;
          last_out = edges;
        end
      end else if (started && out_count < beats) begin
        bad("gap in direct stream output after start");
      end
    end
  endtask

  initial begin
    errors = 0; edges = 0; out_count = 0; started = 0;
    first_in = -1; last_in = -1; first_out = -1; last_out = -1;
    if (!$value$plusargs("IN=%s", in_file)) in_file = "";
    if (!$value$plusargs("EXP=%s", exp_file)) exp_file = "";
    if (!$value$plusargs("OUT=%s", out_file)) out_file = "";
    if (!$value$plusargs("BEATS=%d", beats)) beats = 25600;
    #1;
    $readmemh(in_file, imem);
    $readmemh(exp_file, emem);
    fdo = $fopen(out_file, "w");
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;
    in_valid = 0;
    in_word = 0;
    #1;
    if (in_ready !== 1'b1) bad("in_ready not high after reset");

    for (idx = 0; idx < beats; idx = idx + 1) begin
      @(negedge clk);
      in_valid = 1;
      in_word = imem[idx];
      #1;
      if (in_ready !== 1'b1) bad("in_ready low in direct stream");
      @(posedge clk);
      #1;
      edges = edges + 1;
      if (idx == 0) first_in = edges;
      last_in = edges;
      handle_output;
    end
    @(negedge clk);
    in_valid = 0;
    in_word = 0;
    wait_cycles = 0;
    while ((out_count < beats) && (wait_cycles < 100)) begin
      @(posedge clk);
      #1;
      edges = edges + 1;
      handle_output;
      wait_cycles = wait_cycles + 1;
    end
    if (out_count != beats) bad("missing direct output beats");
    for (j = 0; j < 3; j = j + 1) begin
      @(posedge clk);
      #1;
      edges = edges + 1;
      if (out_valid !== 1'b0) bad("out_valid not low after stream drain");
    end
    $fclose(fdo);
    if (errors == 0 && out_count == beats)
      $display("PASS k_direct_stream beats=%0d edges=%0d errors=0 first_in=%0d last_in=%0d first_out=%0d last_out=%0d first_in_to_first_out=%0d last_in_to_first_out=%0d first_in_to_last_out=%0d in_ready_always=1",
        beats, edges, first_in, last_in, first_out, last_out,
        first_out - first_in, first_out - last_in, last_out - first_in + 1);
    else
      $display("FAIL k_direct_stream beats=%0d out_count=%0d edges=%0d errors=%0d",
        beats, out_count, edges, errors);
    $finish;
  end
endmodule
