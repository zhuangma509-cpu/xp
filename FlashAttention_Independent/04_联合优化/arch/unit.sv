`timescale 1ns/1ps
// Independent exact divisions in the fixture only. The DUT has no '/'.
module unit;
    parameter DEPTH=4;
    reg clk=0, run=0, valid=0, ce=0;
    reg [34:0] u;
    reg [20:0] d;
    reg [19:0] coeff;
    reg [3:0] label;
    wire [15:0] y;
    wire [19:0] actual;
    wire [3:0] returned;
    wire done;
`ifdef RECIP
    row_recip prepare(clk,run,valid,label,d,done,returned,actual);
    satdiv dut(clk,ce,u,d,coeff,y);
`else
    satdiv dut(clk,ce,u,d,y);
`endif
    reg [15:0] expect_q [0:DEPTH-1];
    reg [34:0] expect_u [0:DEPTH-1];
    reg [20:0] expect_d [0:DEPTH-1];
    reg [23:0] expect_coef [0:9];
    reg [9:0] sent;
    integer count=0,accepted=0,checked=0,ready=0,exhaust=0;
    integer low=0, two=0, half=0, tie15=0, sat=0, stalls=0, odd=0;
    integer lane,j,k,z,rnd,offset;
    reg [63:0] num,q,res,est,prod,coef,den,xx,numerator;
    reg [31:0] seed=32'h31218cf3;
    function automatic [31:0] next(input reg [31:0] x);
       reg [31:0] t;
       begin t=x^(x<<13);t=t^(t>>17);next=t^(t<<5); end
    endfunction
    task drive(input reg [63:0] vd,vu, input reg row_valid, enable, keep);
       reg [2:0] shift;
       integer i;
       reg [15:0] before_hold;
       begin
           d=vd;u=vu;
           if(d!==vd || d<65535 || d>1048576 || vu>64'h7ffffffff) $fatal(1,"bad vector");
           valid=row_valid;
           label=count%16;
           ce=enable;
           run=keep;
           shift=0;
           while((vd<<shift)<1048576) shift=shift+1;
           coef=64'd137438953472/(vd<<shift);
           if(coef>131071) coef=131071;
           coeff={shift,coef[16:0]};
           num=vu*2;
           q=num/vd;
           res=num%vd;
           est=(vu*coef)>>(36-shift);
           if(ce && valid) begin
               if(num>=65535*vd) sat=sat+1;
               else begin
                 if(est>q || q-est>1) $fatal(1,"bound");
                 if(est<q) low=low+1;
                 if((num-est*vd)*2>3*vd) two=two+1;
                 if((num-est*vd)*2==3*vd) tie15=tie15+1;
                 if(2*res==vd) begin half=half+1; if(q[0]) odd=odd+1; end
               end
           end
           if(2*res>vd || (2*res==vd && q[0])) q=q+1;
           if(q>65535) q=65535;
           #1;
           before_hold=y;
           if(ce) begin
               for(i=DEPTH-1;i>0;i=i-1) begin
                   expect_q[i]=expect_q[i-1]; expect_u[i]=expect_u[i-1]; expect_d[i]=expect_d[i-1];
               end
               expect_q[0]=q; expect_u[0]=u; expect_d[0]=d;
               accepted=accepted+1;
           end else stalls=stalls+1;
           for(i=9;i>0;i=i-1) expect_coef[i]=expect_coef[i-1];
           expect_coef[0]={label,coeff};
           sent=run?{sent[8:0],valid}:0;
           clk=1;
           #1;
           if(!ce && y!==before_hold) $fatal(1,"CE did not hold");
           if(accepted>=DEPTH && ce) begin
               if(y!==expect_q[DEPTH-1]) $fatal(1,"D=%0d U=%0d want=%0d got=%0d",expect_d[DEPTH-1],expect_u[DEPTH-1],expect_q[DEPTH-1],y);
               checked=checked+1;
           end
`ifdef RECIP
           if(done!==sent[9]) $fatal(1,"coefficient valid or reset mismatch");
           if(done) begin
               if({returned,actual}!==expect_coef[9]) $fatal(1,"coefficient tag=%h actual=%h expected=%h",returned,actual,expect_coef[9]);
               ready=ready+1;
           end
`endif
           clk=0;
           count=count+1;
           #1;
       end
    endtask
    initial begin
        sent=0;
        drive(65536,0,0,0,0);
        // A reset with live coefficient tags invalidates all older tags.
        for(j=0;j<6;j=j+1) drive(65535+j,17*j,1,1,1);
        drive(1048576,0,0,0,0);
        for(j=65535;j<=1048576;j=j+1) begin
`ifndef ALL_D
            if(j>67535 && j<1046576) j=1046576;
`endif
            // Randomize the integer part as well as the residual in the
            // non-saturating region, so even the smallest D gets exercised.
            seed=next(seed); den=j;
            xx=(seed%65535)*den;
            seed=next(seed); numerator=(xx+seed%den)>>1;
            drive(den,numerator,1,1,1);
            exhaust=exhaust+1;
        end
        // q0 one too low exactly at 1.5 D; both parity cases.
        drive(66264,64'd2171255922,1,1,1);
        drive(66264,64'd2171289054,1,1,1);
        // Saturation and tie thresholds, 2^24-1 to 2^24+1 in compact C.
        for(k=16;k<=20;k=k+1) for(offset=-2;offset<=2;offset=offset+1) begin
            if((1<<k)+offset>=65535 && (1<<k)+offset<=1048576) begin
                rnd=(1<<k)+offset; den=rnd;
                for(z=0;z<32;z=z+1) begin
                    xx=z<16?z:65535-(z-16);
                    for(lane=0;lane<5;lane=lane+1) begin
                        numerator=(xx*den+(den>>1)+lane-2)>>1;
                        drive(den,numerator,1,1,1);
                        if(z==0) drive(den,64'h7ffffffff,1,0,1);
                    end
                end
                for(z=0;z<3;z=z+1) drive(den,(64'd16777215+z)<<10,1,1,1);
                drive(den,64'h7ffffffff,1,1,1);
                drive(den,0,1,1,1);
            end
        end
        for(j=0;j<40000;j=j+1) begin
            seed=next(seed);den=65535+(seed%983042);
            seed=next(seed);xx=seed;
            seed=next(seed);numerator={seed[2:0],xx[31:0]};
            drive(den,numerator,seed[5],seed[1:0]!=0,1);
        end
        for(j=0;j<DEPTH+11;j=j+1) drive(65536,0,0,1,1);
        if(!tie15 || !low || !two || !half || !sat || !odd || odd>=half) $fatal(1,"coverage");
        $display("PASS depth=%0d distinct_d=%0d coeff_checks=%0d outputs=%0d stalls=%0d estimate_low=%0d v_above_1p5=%0d ties=%0d odd=%0d v_equal_1p5=%0d saturated=%0d",DEPTH,exhaust,ready,checked,stalls,low,two,half,odd,tie15,sat);
        $finish;
    end
endmodule
