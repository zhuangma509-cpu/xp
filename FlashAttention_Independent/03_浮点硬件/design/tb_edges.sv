`timescale 1ns/1ps
// The same directed edge vectors drive the RTL and each independently
// exported post-route functional netlist. Only the public ports are used.
module tb_edges;
    reg clk=0, rst_n=0, ce=0, vin=0, first=0, last=0;
    reg [15:0] a=0, b=0;
    reg [7:0] tag=0;
    wire vout, nan, ix, olast;
    wire [7:0] otag, fp;
    wire signed [36:0] prod;
    wire signed [41:0] sum;
    always #7 clk = ~clk;

`ifdef QUANT
    localparam L=2;
    fp8_quant dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(vin),.in_uq(a),
                  .out_valid(vout),.out_fp(fp),.out_inexact(ix));
    wire [52:0] got={44'd0,fp,ix};
`elsif MUL
    localparam L=2;
    fp8_mul dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(vin),
                .in_a(a[7:0]),.in_b(b[7:0]),.out_valid(vout),.out_prod(prod),.out_nan(nan));
    wire [52:0] got={15'd0,prod,nan};
`elsif DOT
    localparam L=3;
    fp8_dot dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(vin),
                .in_a(a[7:0]),.in_b(b[7:0]),.in_tag(tag),.in_first(first),.in_last(last),
                .out_valid(vout),.out_sum(sum),.out_tag(otag),.out_last(olast),.out_nan(nan));
    wire [52:0] got={sum,otag,olast,nan,1'b0};
`elsif QK
    localparam L=5;
    fp8_qk dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(vin),
               .in_a(a),.in_b(b),.in_tag(tag),.in_first(first),.in_last(last),
               .out_valid(vout),.out_sum(sum),.out_tag(otag),.out_last(olast),
               .out_nan(nan),.out_inexact(ix));
    wire [52:0] got={sum,otag,olast,nan,ix};
`endif
    reg [52:0] want[0:L-1];
    reg [L-1:0] valid;
    integer checked=0, cycle=0;
    task automatic drive(input reg reset_n, enable, good,
                         input reg [15:0] x, y, input reg [7:0] label_in,
                         input reg start_vec, end_vec,
                         input reg signed [41:0] value,
                         input reg poison, rounded);
        integer j;
        begin
            @(negedge clk);
            rst_n=reset_n; ce=enable; vin=good; a=x; b=y;
            tag=label_in; first=start_vec; last=end_vec;
            if (!reset_n) valid='0;
            else if (enable) begin
                valid={valid[L-2:0],good};
                for (j=L-1; j>0; j=j-1) want[j]=want[j-1];
`ifdef QUANT
                want[0]={44'd0,value[7:0],rounded};
`elsif MUL
                want[0]={15'd0,value[36:0],poison};
`else
                want[0]={value,label_in,end_vec,poison,rounded};
`endif
            end
            @(posedge clk); #1;
            cycle=cycle+1;
            if (valid[L-1] !== vout || (vout && got !== want[L-1]))
                $fatal(1,"cycle=%0d got=%b/%h expected=%b/%h",cycle,vout,got,valid[L-1],want[L-1]);
            if (vout && ce) begin
                $display("EDGE %0d %014x",cycle,got);
                checked=checked+1;
            end
        end
    endtask
    task automatic stall;
        begin drive(1,0,1,'1,'1,'1,1,1,0,0,0); end
    endtask
    task automatic bubble;
        begin drive(1,1,0,'1,'1,'1,1,1,0,0,0); end
    endtask
    integer i;
    initial begin
        repeat (10) @(posedge clk); // clear the startup GSR of the Xilinx netlist
        drive(0,0,1,0,0,0,0,0,0,0,0);
        drive(1,1,1,0,0,0,1,1,0,0,0);
        drive(0,0,1,'1,'1,'1,1,1,0,0,0); // reset dominates CE, discard previous item
`ifdef QUANT
        drive(1,1,1,0,0,0,0,0,'h00,0,0);
        drive(1,1,1,1,0,0,0,0,'h02,0,0);
        stall();
        drive(1,1,1,3,0,0,0,0,'h06,0,0);
        drive(1,1,1,4,0,0,0,0,'h08,0,0);
        bubble();
        drive(1,1,1,272,0,0,0,0,'h38,0,1); // midpoint rounds down
        drive(1,1,1,273,0,0,0,0,'h39,0,1); // sticky bit changes decision
        drive(1,1,1,304,0,0,0,0,'h3a,0,1); // midpoint rounds up
        drive(1,1,1,496,0,0,0,0,'h40,0,1); // carry into exponent
        drive(1,1,1,65535,0,0,0,0,'h78,0,1);
`elsif MUL
        drive(1,1,1,'h01,'h81,0,0,0,-1,0,0);
        drive(1,1,1,'h7e,'hfe,0,0,0,-42'sd52613349376,0,0);
        stall();
        drive(1,1,1,'h80,'hfe,0,0,0,0,0,0);
        drive(1,1,1,'h7f,'h00,0,0,0,0,1,0);
        bubble();
        drive(1,1,1,'h38,'hff,0,0,0,0,1,0);
        drive(1,1,1,'hfe,'hfe,0,0,0,42'sd52613349376,0,0);
`elsif DOT
        for (i=1;i<=32;i=i+1) begin
            drive(1,1,1,'h7e,'hfe,8'h80,i==1,i==32,-42'sd52613349376*i,0,0);
            if (i==9) stall();
        end
        // Two independent 8-term PV blocks. Second subtracts a large pair
        // while preserving a single quantum below the scale of the peak.
        for (i=1;i<=8;i=i+1)
            drive(1,1,1,'h38,'h40,8'h81,i==1,i==8,524288*i,0,0);
        drive(1,1,1,'h7e,'h7e,8'h82,1,0,42'sd52613349376,0,0);
        drive(1,1,1,'h01,'h01,8'h82,0,0,42'sd52613349377,0,0);
        bubble();
        drive(1,1,1,'h7e,'hfe,8'h82,0,0,1,0,0);
        for (i=4;i<=8;i=i+1)
            drive(1,1,1,'h00,'h80,8'h82,0,i==8,1,0,0);
        drive(1,1,1,'hff,'h38,8'h83,1,0,0,1,0);
        drive(1,1,1,'h38,'h38,8'h83,0,1,0,1,0);
        drive(1,1,1,'h38,'h38,8'h84,1,1,262144,0,0);
`elsif QK
        for (i=1;i<=32;i=i+1) begin
            drive(1,1,1,65535,65535,8'hfd,i==1,i==32,42'sd17179869184*i,0,1);
            if (i==8) stall();
        end
        for (i=1;i<=32;i=i+1)
            drive(1,1,1,1,1,8'hfe,i==1,i==32,4*i,0,0);
        drive(1,1,1,272,256,8'hff,1,0,262144,0,1);
        bubble();
        drive(1,1,1,256,256,8'hff,0,1,524288,0,1);
        drive(1,1,1,256,256,0,1,1,262144,0,0);
`endif
        repeat (L+1) bubble();
        if (checked==0) $fatal(1,"empty run");
        $display("PASS_EDGES checked=%0d cycles=%0d",checked,cycle);
        $finish;
    end
endmodule
