`timescale 1ns/1ps
module tb_tool_smoke;
    reg [7:0] a, b;
    wire [15:0] p = a * b;
    wire [8:0] s = a + b;
    integer errors;
    initial begin
        errors = 0;
        a = 8'd17; b = 8'd23; #1;
        if (p !== 16'd391) errors = errors + 1;
        if (s !== 9'd40) errors = errors + 1;
        a = 8'd255; b = 8'd255; #1;
        if (p !== 16'd65025) errors = errors + 1;
        if (s !== 9'd510) errors = errors + 1;
        if (errors == 0) $display("PASS: tool_smoke mul/add errors=0");
        else $display("FAIL: tool_smoke errors=%0d", errors);
        $finish;
    end
endmodule
