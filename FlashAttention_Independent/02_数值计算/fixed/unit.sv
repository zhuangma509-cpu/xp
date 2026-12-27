`timescale 1ns/1ps
// Directly use the candidate's storage, two CE merge stages and original divider.
module fixed_unit #(parameter integer DROP=10);
    localparam integer BW=34-DROP;
    reg clk=0,ce=0;
    reg [33:0] left,right;
    reg [15:0] alpha;
    reg [20:0] d,d1,d2;
    wire [BW-1:0] b0,b1;
    wire [BW:0] c;
    wire [15:0] y;
    pv_quant #(.DROP(DROP)) first(left,b0), second(right,b1);
    pv_merge #(.DROP(DROP)) m(clk,ce,b0,b1,alpha,c);
    always @(posedge clk) if (ce) begin d1<=d; d2<=d1; end
    satdiv div(clk,ce,{c,{DROP{1'b0}}},d2,y);

    integer fi,fo,n,j,k,stalls=0,mc=0,dy=0;
    reg [BW-1:0] want0,want1;
    reg [BW:0] wantc,cpipe[0:1];
    reg [15:0] wanty,ypipe[0:17];
    reg [BW:0] holdc;
    reg [15:0] holdy;
    task automatic step(input integer advance);
        begin
            ce=advance; #2;
            if(advance && j<n && {b0,b1}!=={want0,want1})
                $fatal(1,"DROP=%0d vector=%0d quantized %h/%h expected %h/%h",DROP,j,b0,b1,want0,want1);
            holdc=c;holdy=y;
            #2; clk=1; #1;
            if(advance) begin
                cpipe[1]=cpipe[0]; cpipe[0]=wantc;
                for(k=17;k>0;k=k-1) ypipe[k]=ypipe[k-1];
                ypipe[0]=wanty;
                if(j>=1 && j<n+1) begin
                    if(c!==cpipe[1]) $fatal(1,"DROP=%0d vector=%0d merged %h expected %h",DROP,j-1,c,cpipe[1]);
                    mc=mc+1;
                end
                if(j>=17 && j<n+17) begin
                    if(y!==ypipe[17]) $fatal(1,"DROP=%0d vector=%0d quotient %h expected %h",DROP,j-17,y,ypipe[17]);
                    $fdisplay(fo,"%04h",y);
                    dy=dy+1;
                end
            end else begin
                if({holdc,holdy}!=={c,y}) $fatal(1,"DROP=%0d CE hold before %0d",DROP,j);
                stalls=stalls+1;
            end
            #2;clk=0;#2;
        end
    endtask
    initial begin
        fi=$fopen("vectors.mem","r");
        fo=$fopen("quotient.mem","w");
        if(!fi || !fo || $fscanf(fi,"%d",n)!=1 || n<=0) $fatal(1,"vector file");
        for(j=0;j<n+17;j=j+1) begin
            if(j%71==2 || (j<100 && j%3==1)) begin
                left=~left;right=~right;alpha=~alpha;d=~d;
                step(0);
                if(j%2==0) step(0);
            end
            if(j<n) begin
                if($fscanf(fi,"%h %h %h %h %h %h %h %h",left,right,alpha,d,want0,want1,wantc,wanty)!=8)
                    $fatal(1,"bad vector %0d",j);
            end else begin
                left=0;right=0;alpha=0;d=21'd65536;wantc=0;wanty=0;
            end
            step(1);
        end
        if(mc!=n || dy!=n) $fatal(1,"missing outputs");
        $fclose(fi); $fclose(fo);
        $display("PASS DROP=%0d vectors=%0d quantizer=%0d merged=%0d quotient=%0d stalls=%0d",DROP,n,2*n,mc,dy,stalls);
        $finish;
    end
endmodule
