`timescale 1ns/1ps
`ifndef MAXW
 `define MAXW 25600
`endif
`ifndef MAXF
 `define MAXF 256
`endif
module tb_k_mid_stream;
  localparam integer MAXW = `MAXW;
  localparam integer MAXF = `MAXF;
  reg clk = 0;
  reg rst_n = 0;
  reg in_valid = 0;
  reg [63:0] in_word = 0;
  wire in_ready;
  wire out_valid;
  wire [31:0] out_word;

  k_mid_pre dut(.clk(clk), .rst_n(rst_n), .in_valid(in_valid),
                .in_ready(in_ready), .in_word(in_word),
                .out_valid(out_valid), .out_word(out_word));

  always #5 clk = ~clk;

  reg [63:0] imem [0:MAXW-1];
  reg [31:0] emem [0:MAXW-1];
  reg [1023:0] ifile, efile, ofile;
  integer nframes, errors, edges, timeout, tail, fdo, i;
  integer in_frame, in_beat, out_frame, out_beat, out_total;
  integer first_in [0:MAXF-1];
  integer last_in [0:MAXF-1];
  integer first_out [0:MAXF-1];
  integer last_out [0:MAXF-1];
  integer fi_interval_min, fi_interval_max, fo_interval_min, fo_interval_max;
  integer lo_interval_min, lo_interval_max;
  integer ready_before;
  integer have_word;
  reg [63:0] cur_word;

  task bad(input [1023:0] why);
    begin
      errors = errors + 1;
      if (errors <= 25)
        $display("MISMATCH k_mid_stream edge=%0d in_frame=%0d in_beat=%0d out_frame=%0d out_beat=%0d %0s in_ready=%b out_valid=%b out_word=%08x",
          edges, in_frame, in_beat, out_frame, out_beat, why, in_ready, out_valid, out_word);
    end
  endtask

  initial begin
    errors = 0; edges = 0; timeout = 0; fdo = 0;
    in_frame = 0; in_beat = 0; out_frame = 0; out_beat = 0; out_total = 0;
    have_word = 0;
    nframes = 1;
    if (!$value$plusargs("FRAMES=%d", nframes)) nframes = 1;
    if (!$value$plusargs("IN=%s", ifile)) ifile = "";
    if (!$value$plusargs("EXP=%s", efile)) efile = "";
    if (!$value$plusargs("OUT=%s", ofile)) ofile = "";
    for (i = 0; i < MAXF; i = i + 1) begin
      first_in[i] = -1; last_in[i] = -1; first_out[i] = -1; last_out[i] = -1;
    end
    #1;
    $readmemh(ifile, imem);
    $readmemh(efile, emem);
    if (ofile != "") begin
      fdo = $fopen(ofile, "w");
      if (fdo == 0) begin $display("FAIL k_mid_stream cannot open output"); $finish; end
    end
    repeat (2) @(posedge clk);
    @(negedge clk);
    rst_n = 1;

    while ((out_total < nframes * 128) && (timeout < nframes * 700 + 2000)) begin
      @(negedge clk);
      if (in_frame < nframes) begin
        in_valid = 1;
        if (!have_word) begin
          cur_word = imem[in_frame * 128 + in_beat];
          have_word = 1;
        end
        in_word = cur_word;
      end else begin
        in_valid = 0;
        in_word = 64'd0;
      end
      #1;
      ready_before = (in_ready === 1'b1) ? 1 : 0;
      if (in_ready !== 1'b0 && in_ready !== 1'b1) bad("in_ready X/Z");
      @(posedge clk);
      #1;
      edges = edges + 1;

      if (in_valid === 1'b1 && ready_before == 1) begin
        if (in_beat == 0) first_in[in_frame] = edges;
        if (in_beat == 127) begin
          last_in[in_frame] = edges;
          in_frame = in_frame + 1;
          in_beat = 0;
        end else begin
          in_beat = in_beat + 1;
        end
        have_word = 0;
      end

      if (out_valid !== 1'b0 && out_valid !== 1'b1) bad("out_valid X/Z");
      else if (out_valid === 1'b1) begin
        if ((^out_word) === 1'bx) bad("out_word X/Z while out_valid");
        if (out_frame >= nframes) bad("extra out_valid beyond frames");
        else begin
          if (out_beat == 0) first_out[out_frame] = edges;
          if (out_beat == 127) last_out[out_frame] = edges;
          if (out_word !== emem[out_frame * 128 + out_beat]) begin
            bad("out word mismatch");
            if (errors <= 25)
              $display("  expect[%0d,%0d]=%08x actual=%08x", out_frame, out_beat,
                       emem[out_frame * 128 + out_beat], out_word);
          end
          if (fdo != 0)
            $fwrite(fdo, "%0d %0d %0d %08x\n", out_frame, out_beat, edges, out_word);
          out_total = out_total + 1;
          if (out_beat == 127) begin
            out_frame = out_frame + 1;
            out_beat = 0;
          end else begin
            out_beat = out_beat + 1;
          end
        end
      end
      timeout = timeout + 1;
    end

    // Tail: make sure no extra outputs are produced.
    for (tail = 0; tail < 5; tail = tail + 1) begin
      @(negedge clk);
      in_valid = 0; in_word = 64'd0;
      @(posedge clk);
      #1;
      edges = edges + 1;
      if (out_valid !== 1'b0) bad("extra out_valid after all frames");
    end
    if (fdo != 0) $fclose(fdo);
    if (out_total != nframes * 128) bad("total output word count");
    if (in_frame != nframes) bad("not all input frames accepted");
    for (i = 0; i < nframes; i = i + 1) begin
      if (first_in[i] < 0 || last_in[i] < 0 || first_out[i] < 0 || last_out[i] < 0)
        bad("missing frame edge record");
    end
    fi_interval_min = 999999; fi_interval_max = -1;
    fo_interval_min = 999999; fo_interval_max = -1;
    lo_interval_min = 999999; lo_interval_max = -1;
    for (i = 0; i + 1 < nframes; i = i + 1) begin
      if (first_in[i+1] - first_in[i] < fi_interval_min) fi_interval_min = first_in[i+1] - first_in[i];
      if (first_in[i+1] - first_in[i] > fi_interval_max) fi_interval_max = first_in[i+1] - first_in[i];
      if (first_out[i+1] - first_out[i] < fo_interval_min) fo_interval_min = first_out[i+1] - first_out[i];
      if (first_out[i+1] - first_out[i] > fo_interval_max) fo_interval_max = first_out[i+1] - first_out[i];
    end
    for (i = 0; i < nframes; i = i + 1) begin
      if (first_out[i] - last_in[i] < lo_interval_min) lo_interval_min = first_out[i] - last_in[i];
      if (first_out[i] - last_in[i] > lo_interval_max) lo_interval_max = first_out[i] - last_in[i];
    end
    if (nframes == 1) begin
      fi_interval_min = 0; fi_interval_max = 0; fo_interval_min = 0; fo_interval_max = 0;
    end
    if (errors == 0 && out_total == nframes * 128 && in_frame == nframes)
      $display("PASS k_mid_stream frames=%0d words=%0d edges=%0d errors=0 first_in0=%0d last_in0=%0d first_out0=%0d last_out0=%0d first_in0_to_first_out=%0d first_in0_to_last_out=%0d last_in0_to_first_out=%0d frame_first_in_interval_min=%0d frame_first_in_interval_max=%0d frame_first_out_interval_min=%0d frame_first_out_interval_max=%0d last_in_to_first_out_min=%0d last_in_to_first_out_max=%0d",
        nframes, out_total, edges, first_in[0], last_in[0], first_out[0], last_out[0],
        first_out[0] - first_in[0], last_out[0] - first_in[0] + 1,
        first_out[0] - last_in[0], fi_interval_min, fi_interval_max,
        fo_interval_min, fo_interval_max, lo_interval_min, lo_interval_max);
    else
      $display("FAIL k_mid_stream frames=%0d words=%0d errors=%0d", nframes, out_total, errors);
    $finish;
  end
endmodule
