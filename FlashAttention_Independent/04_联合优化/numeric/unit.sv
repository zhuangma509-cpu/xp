`timescale 1ns/1ps
module unit;
    reg clk=0, ce=0;
    reg [36:0] d=0;
    wire [15:0] zf,zw;
    fine_lane #(.E(1)) f(.clk(clk),.ce(ce),.d(d),.z(zf));
    wide_lane #(.E(1)) w(.clk(clk),.ce(ce),.d(d),.z(zw));
    integer fd,total,i,j,valid=0,checked=0,holds=0,tf=0,tw=0;
    reg [71:0] pending[0:3],rec;
    reg [31:0] held;
    task automatic tick(input en);
        begin
            ce=en;
            held={zf,zw};
            #1;
            if (en && valid>=3 && valid<total+3) begin
                tf=tf+(f.precise.full[15:0]==16'h8000);
                tw=tw+(w.precise.full[15:0]==16'h8000);
            end
            clk=1;
            #1;
            if(!en) begin
                if({zf,zw}!==held) $fatal(1,"lost hold d=%d",d);
                holds=holds+1;
            end else begin
                for(j=3;j>0;j=j-1) pending[j]=pending[j-1];
                pending[0]=rec;
                if(valid>=3 && valid<total+3) begin
                    if({zf,zw}!==pending[3][31:0])
                        $fatal(1,"i=%d d=%d expected=%h got=%h",valid-3,pending[3][68:32],pending[3][31:0],{zf,zw});
                    checked=checked+1;
                end
                valid=valid+1;
            end
            clk=0;
            #1;
        end
    endtask
    initial begin
        if(!$value$plusargs("N=%d",total)) $fatal(1,"missing N");
        fd=$fopen("unit.bin","rb");
        if(!fd) $fatal(1,"cannot open input");
        for(i=0;i<total+3;i=i+1) begin
            if(i<16 || i%251==0 || i>=1048575) begin
                d=~d; tick(0);
                if (i%7==0) begin
                    d=37'd0; tick(0);
                    d=37'h1fffffffff; tick(0);
                end
            end
            if(i<total) begin
                if($fread(rec,fd)!=9) $fatal(1,"missing data i=%d",i);
            end else rec=0;
            d=rec[68:32]; tick(1);
        end
        if(checked!=total || $fgetc(fd)!=-1 || !holds || !tf || !tw) $fatal(1,"incomplete unit sweep");
        $display("PASS fine=%d wide=%d holds=%d fine_ties=%d wide_ties=%d",checked,checked,holds,tf,tw);
        $finish;
    end
endmodule
