`timescale 1ns/1ps
module equal_tb;
    reg [99:0] c;
    reg [20:0] d;
    wire [139:0] u;
    wire [20:0] den;
    equal_fix adapter(.c(c),.d(d),.u(u),.den(den));
    integer fd,i,count=0,maxima=0;
    reg [255:0] row;
    initial begin
        fd=$fopen("equal.bin","rb");
        if(!fd) $fatal(1,"open");
        while($fread(row,fd)==32) begin
            {d,c}=row[120:0]; #1;
            if(d==21'd1048560) begin
                maxima=maxima+1;
                if(den!==21'd1048576) $fatal(1,"bad den");
                for(i=0;i<4;i=i+1)
                    if(u[35*i+:35]!=={row[128+20*i+:20],15'd0}) $fatal(1,"sum i=%d n=%d",i,count);
            end else if(den!==d) $fatal(1,"bad normal den");
            else for(i=0;i<4;i=i+1)
                if(u[35*i+:35]!=={c[25*i+:25],10'd0}) $fatal(1,"bad normal u");
            count=count+1;
        end
        if(!maxima || !count || maxima==count) $fatal(1,"coverage");
        $display("PASS vectors=%0d equal=%0d",count,maxima);
        $finish;
    end
endmodule
