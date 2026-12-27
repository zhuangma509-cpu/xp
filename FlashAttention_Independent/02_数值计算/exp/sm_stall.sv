`timescale 1ns/1ps
module sm_stall;
    reg clk=0,rst_n=0,capture=0,start=0,kv=0,qb=0,accept=1;
    reg [2:0] cr;
    reg [295:0] scores;
    reg [295:0] memory[0:7];
    wire ready, valid, qtag, ktag, bypass;
    wire [2:0] rd,row;
    wire [127:0] weights;
    wire [15:0] alpha,ng,nexp,na,np,nv;
    wire [18:0] denom;
    wire [36:0] old,fin;
    opt_sm #(.E(1)) dut(.clk(clk),.rst_n(rst_n),.capture(capture),.cr(cr),.scores(scores),
        .start(start),.kv(kv),.qb(qb),.ready(ready),.rd(rd),.sd(memory[rd]),.valid(valid),
        .accept(accept),.row(row),.qtag(qtag),.ktag(ktag),.old(old),.fin(fin),.alpha(alpha),
        .bypass(bypass),.denom(denom),.weights(weights),.dbg_go_count(ng),.dbg_exp_batches(nexp),
        .dbg_alpha_batches(na),.dbg_p_batches(np),.dbg_valid_batches(nv));
    reg [319:0] packed_scores;
    reg [247:0] truth_in;
    reg [247:0] truth[0:7];
    reg [127:0] p;
    reg [15:0] a;
    reg [23:0] sum;
    reg [39:0] amax,bmax;
    reg [15:0] rng=16'h7351;
    integer fid,rf,frame,block,i,j,n,delay,passed=0,holds=0,nframes,consecutive=0,longest=0;
    task automatic tick;
        begin
            #2;clk=1;#1;clk=0;#1;
        end
    endtask
    initial begin
        fid=$fopen("scores.bin","rb");
        rf=$fopen("rows.bin","rb");
        if(!fid||!rf||!$value$plusargs("N=%d",nframes)) $fatal(1,"input");
        for(frame=0;frame<nframes;frame=frame+1) begin
            rst_n=0;tick();rst_n=1;
            for(block=0;block<4;block=block+1) begin
                qb=block[1];kv=block[0];capture=1;
                for(i=0;i<8;i=i+1) begin
                    if($fread(packed_scores,fid)!=40 || $fread(truth_in,rf)!=31) $fatal(1,"truncated rows");
                    truth[i]=truth_in;
                    for(j=0;j<8;j=j+1)
                        memory[i][j*37+:37]=packed_scores[j*40+:37];
                    cr=i;scores=memory[i];tick();
                end
                capture=0;
                repeat(4) tick();
                if(ready!==1) $fatal(1,"not ready f=%0d b=%0d",frame,block);
                start=1;tick();start=0;delay=0;n=0;
                while(n<8) begin
                    delay=delay+1;
                    if(delay>150) $fatal(1,"hang f=%0d b=%0d",frame,block);
                    rng={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};
                    accept=rng[0];
                    #1;
                    if(valid===1'b1) begin
                        {p,a,sum,amax,bmax}=truth[n];
                        if({qtag,ktag,row,weights,alpha,denom,old,fin,bypass}!==
                           {qb,kv,n[2:0],p,a,sum[18:0],amax[36:0],bmax[36:0],kv&&(amax==bmax)})
                            $fatal(1,"id=%0d block=%0d row=%0d got=%h/%h expected=%h/%h",frame,block,n,weights,alpha,p,a);
                        if(accept) begin n=n+1;passed=passed+1;consecutive=0;end
                        else begin
                            holds=holds+1;consecutive=consecutive+1;
                            if(consecutive>longest) longest=consecutive;
                        end
                    end else if(valid!==1'b0) $fatal(1,"unknown valid");
                    tick();
                end
                accept=1;
                if(valid!==1'b0) $fatal(1,"unexpected extra row");
            end
            if({ng,nexp,na,np,nv}!=={16'd4,16'd34,16'd2,16'd32,16'd32}) $fatal(1,"batch counts");
        end
        if(passed!=32*nframes||!holds||$fgetc(fid)!=-1||$fgetc(rf)!=-1) $fatal(1,"incomplete");
        $display("PASS frames=%0d rows=%0d holds=%0d longest=%0d",nframes,passed,holds,longest);
        $finish;
    end
endmodule
