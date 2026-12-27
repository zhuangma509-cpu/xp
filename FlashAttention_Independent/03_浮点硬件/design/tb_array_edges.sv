`timescale 1ns/1ps
// Four consecutive tiles. Verify each output lane and each cycle including
// two discarded partial transactions and a stop on a valid result.
module tb_array_edges;
    reg clk=0, rst_n=0, ce=0, vin=0, first=0, last=0;
    reg [127:0] a=0, b=0;
    reg [7:0] tag=0;
    wire valid;
    wire [7:0] out_tag;
    wire [2:0] row_idx;
    wire [303:0] scores;
    always #7 clk = ~clk;
    fp8_qk8 dut(.clk(clk),.rst_n(rst_n),.ce(ce),.in_valid(vin),
                .in_a(a),.in_b(b),.in_first(first),.in_last(last),.in_tag(tag),
                .out_valid(valid),.out_tag(out_tag),.out_row(row_idx),.out_scores(scores));
    integer t, i, d, n, r, j, checked=0;
    reg [37:0] want;
    reg [315:0] held;
    initial begin
        repeat (12) @(posedge clk);
        // Discard two completed blocks in flight.
        repeat (2) begin
            @(negedge clk); rst_n=1; ce=1; vin=1;
            for (i=0;i<32;i=i+1) begin
                first=i==0; last=i==31; a='1; b='1;
                @(negedge clk);
            end
            rst_n=0; ce=0;
            @(posedge clk); #1;
            if (valid !== 1'b0) $fatal(1,"did not reset");
        end
        for (t=1;t<=149;t=t+1) begin
            @(negedge clk);
            rst_n=1; ce=1; vin=t<=128; d=(t-1)%32;
            first=d==0; last=d==31; tag=last ? (8'hc0+(t-1)/32) : 8'hfe;
            for (i=0;i<8;i=i+1) begin
                case ((t-1)/32)
                    0: begin a[16*i+:16]=(i+1)*256; b[16*i+:16]=(8-i)*256; end
                    1: begin a[16*i+:16]=65535; b[16*i+:16]=65535; end
                    2: begin a[16*i+:16]=(d==3*i); b[16*i+:16]=(d==3*(7-i)); end
                    3: begin a[16*i+:16]=272+i%2; b[16*i+:16]=256; end
                    default: begin a[16*i+:16]=0; b[16*i+:16]=0; end
                endcase
            end
            @(posedge clk); #1;
            r=(t-44)%32; n=(t-44)/32;
            if (t>=44 && r<8 && n<4) begin
                if (valid!==1 || row_idx!==r[2:0] || out_tag!==(8'hc0+n))
                    $fatal(1,"t=%0d tile=%0d row=%0d valid=%b tag=%h got_row=%h",t,n,r,valid,out_tag,row_idx);
                for (j=0;j<8;j=j+1) begin
                    case (n)
                        0: want=(r+1)*(8-j)*32*65536;
                        1: want=38'd137438953472;
                        2: want=(r+j==7);
                        3: want=r%2 ? 36*65536 : 32*65536;
                    endcase
                    if (scores[38*j+:38] !== want)
                        $fatal(1,"t=%0d col=%0d want=%h got=%h",t,j,want,scores[38*j+:38]);
                    checked=checked+1;
                end
                $display("ROW %0d %h %h %076x",t,out_tag,row_idx,scores);
            end else if (valid!==0) $fatal(1,"extra valid at %0d",t);
            if (t==44) begin
                held={valid,out_tag,row_idx,scores};
                @(negedge clk); ce=0; vin=1; first=1; last=1; tag=0; a=0; b=0;
                @(posedge clk); #1;
                if ({valid,out_tag,row_idx,scores} !== held) $fatal(1,"stall");
            end
        end
        if (checked!=256) $fatal(1,"incomplete run");
        $display("PASS_ARRAY_EDGES scores=%0d first=44 last=147 ce_stalls=1",checked);
        $finish;
    end
endmodule
