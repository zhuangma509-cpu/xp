`timescale 1ns/1ps
// Exhaust all half-integers and their nearest neighbours; cover both endpoints
// of the permitted total error interval even when a split is not reachable.
module check_ties;
    parameter LAT=6;
    reg clk=0,ce=1;
    reg [34:0] u;
    reg [20:0] d;
    wire [15:0] y;
    satdiv dut(clk,ce,u,d,y);
    reg [15:0] oracle [0:LAT-1];
    integer source [0:LAT-1],err [0:LAT-1];
    integer issued=0,checked=0,ties=0,delta_count=0,would_miss=0;
    task automatic test(input integer s,input integer delta,input integer is_equal);
        integer k;
        reg [36:0] raw,quo,rem,approx;
        begin
            d=is_equal ? 21'd1048560 : 21'd1048559;
            raw=(s*32-delta); raw=raw<<11;
            u=raw[35:1];quo=raw/d;rem=raw%d;
            approx=quo+(2*rem>d || (2*rem==d && quo[0]));
            if(approx>65535)approx=65535;
            for(k=LAT-1;k>0;k=k-1) begin
                oracle[k]=oracle[k-1];source[k]=source[k-1];err[k]=err[k-1];
            end
            oracle[0]=is_equal ? (s/16+(s%16>8 || (s%16==8 && s[4]))) : approx;
            if(is_equal && approx!=oracle[0])would_miss=would_miss+1;
            if(is_equal && s%16==8)ties=ties+1;
            if(!is_equal)delta_count=delta_count+1;
            source[0]=s;err[0]=delta;issued=issued+1;
            #1;clk=1;#1;
            if(issued>=LAT) begin
               if(oracle[LAT-1]!==y)$fatal(1,"sum=%d delta=%d got=%d expected=%d",source[LAT-1],err[LAT-1],y,oracle[LAT-1]);
               checked=checked+1;
            end
            clk=0;#1;
        end
    endtask
    integer s,j,lo,hi;
    initial begin
        for(s=0;s<=1048560;s=s+1) if((s%16>=7 && s%16<=9)||s<17||s>1048543||s%4093==0) begin
            lo=(s+2047)/2048-1;hi=s/2048+1;
            if(lo<0)lo=0;if(hi>512)hi=512;if(s==0)hi=0;
            for(j=lo;j<=hi;j=j+1) begin
                test(s,j,1);
                if(s%16==8)test(s,j,0);
            end
        end
        for(j=1;j<LAT;j=j+1)test(0,0,1);
        if(ties<131000 || would_miss<60000 || delta_count!=ties)$fatal(1,"coverage");
        $display("PASS LAT=%0d checked=%0d halfCases=%0d neighboringD=%0d originalRoundingMisses=%0d",LAT,checked,ties,delta_count,would_miss);
        $finish;
    end
endmodule
