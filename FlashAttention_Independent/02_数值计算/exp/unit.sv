`timescale 1ns/1ps
module unit;
    reg clk=0, ce=0;
    reg [36:0] d=0;
    wire [15:0] z0,z1,z2;
    wire [47:0] z = {z0,z1,z2};
    opt_exp_lane #(.E(0)) lut(clk,ce,d,z0);
    frozen_lane #(.E(1)) base2(clk,ce,d,z1);
    opt_exp_lane #(.E(1)) curve10(clk,ce,d,z2);
    reg [87:0] words[0:3], rec;
    reg [47:0] held;
    integer file,got,total=0,checked=0,stalls=0,cycle=0,n;
    integer ties=0,odd_ties=0;
    task automatic tick(input reg en);
        integer i;
        begin
            ce=en; held=z;
            #2;
            if (en && cycle>=3 && cycle<total+3) begin
                if (curve10.curve10.p3[9:0]==10'd512) begin
                    ties=ties+1;
                    if(curve10.curve10.c3[0]) odd_ties=odd_ties+1;
                end
            end
            clk=1; #1;
            if (!en) begin
                stalls=stalls+1;
                if(z!==held) $fatal(1,"stall cycle=%0d held=%h got=%h",cycle,held,z);
            end else begin
                for(i=3;i>0;i=i-1) words[i]=words[i-1];
                words[0]=rec;
                if(cycle>=3 && cycle<total+3) begin
                    if(z!==words[3][47:0])
                        $fatal(1,"index=%0d d=%0d expected=%h got=%h",cycle-3,words[3][84:48],words[3][47:0],z);
                    checked=checked+1;
                end
                cycle=cycle+1;
            end
            #1;clk=0;
        end
    endtask
    initial begin
        if(!$value$plusargs("N=%d",total)) $fatal(1,"missing N");
        file=$fopen("points.bin","rb");
        if(!file) $fatal(1,"open");
        for(n=0;n<total+3;n=n+1) begin
            if(n<24 || n%521==0 || n>=1048574) begin
                d=~d;tick(0);
                if(n%7==0) begin d=37'h1fffffffff;tick(0);d=0;tick(0);end
            end
            if(n<total) begin
                got=$fread(rec,file);
                if(got!=11) $fatal(1,"short input n=%0d bytes=%0d",n,got);
            end else rec=0;
            d=rec[84:48];
            tick(1);
        end
        if(checked!=total || $fgetc(file)!=-1 || !odd_ties || !stalls) $fatal(1,"bad coverage");
        $display("PASS lut=%0d base2=%0d curve10=%0d holds=%0d ties=%0d odd_C_ties=%0d",checked,checked,checked,stalls,ties,odd_ties);
        $finish;
    end
endmodule
