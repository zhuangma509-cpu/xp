`timescale 1ns/1ps
// Directed, four-state test. A frame pair changes only the final V response.
// Each Q selects one K by a 65535^2 dot product. Both integer algorithms
// zero all other weights, and a single surviving V rounds back to itself.
// Fixture preloads the teacher SRAM at negedge for adjacent starts.
module halves;
    reg clk=0, rst_n=0, start=0;
    reg [10:0] q,k,v,o;
    wire busy,done,wr;
    wire [7:0] en;
    wire [87:0] addr;
    wire [127:0] wd,rd;
    flash_attention_top #(.EXP_MODE(1)) dut(clk,rst_n,start,busy,done,q,k,v,o,wr,en,addr,wd,rd);
    simple_sram_8port #(.ADDR_W(11),.DEPTH(2048)) ram(clk,wr,en,addr,wd,rd);
    always #5 clk=!clk;
    integer frame,i,j,c,z,a,nr,nw,nb,ns,nchange,which,bitno;
    reg [63:0] seen;
    reg [15:0] expected [0:511];
    reg [15:0] last [0:511];
    reg [1535:0] viewed;
    reg [127:0] last_response;
    // Four permutations force row 15 into both the ordinary and paired blocks.
    function automatic integer key(input integer row);
        key=(row ^ ((frame/2)*5));
    endfunction
    function automatic [15:0] value(input integer pos);
        value=(pos*40503+(frame/2)*13141) ^ ((frame[0] && pos>=504)?16'hffff:0);
    endfunction
    initial begin
        repeat(4) @(negedge clk);
        rst_n=1;
        for(frame=0;frame<8;frame=frame+1) begin
            for(i=0;i<512;i=i+1) begin
                ram.mem[i]=(i%32==key(i/32))?16'hffff:0;
                ram.mem[512+i]=(i%32==i/32)?16'hffff:0;
                ram.mem[1024+i]=value(i);
                ram.mem[1536+i]='x;
                expected[i]=value(key(i/32)*32+(i%32));
            end
            seen=0; viewed=0; nr=0; nw=0; nb=0; ns=0;
            q=0;k=512;v=1024;o=1536;
            for(c=1;c<=320;c=c+1) begin
                start=(c==1 || c==193 || c==194 || c==320);
                if(c!=1) begin q='x;k='x;v='x;o='x;end
                @(posedge clk);
                if({busy,done}!=={(c!=1),(c==1 && frame>0)}) $fatal(1,"control f=%d c=%d",frame,c);
                if((^en)===1'bx || (^wr)===1'bx || (en!=0 && en!=255) ||
                   ((c>=2 && c<=193)!=(en==255 && !wr)) || (wr && en!=255))
                    $fatal(1,"enable f=%d c=%d",frame,c);
                if(en==255) begin
                    for(j=0;j<8;j=j+1) begin
                        a=addr[11*j+:11];
                        if((^a)===1'bx) $fatal(1,"unknown address");
                        if(!wr) begin
                            if(a>=1536 || viewed[a]!==0 || rd[16*j+:16]!==ram.mem[a]) $fatal(1,"read");
                            viewed[a]=1;
                            if(c==193 && a!=1528+j) $fatal(1,"final read");
                        end else if(a!==1536+8*nw+j || wd[16*j+:16]!==expected[8*nw+j])
                            $fatal(1,"commit f=%d c=%d z=%d lane=%d",frame,c,nw,j);
                    end
                    if(wr) nw=nw+1; else nr=nr+1;
                end
                if(c==193) last_response=rd;
                if(c==194 && (dut.response!==last_response || !wr || nw!=1 || rd!==0 ||
                   {dut.core.rsp_valid,dut.core.rsp_kind,dut.core.rsp_line,dut.core.returned}!==
                       {1'b1,2'd2,6'd63,8'd191})) $fatal(1,"pending response at read / write turn");
                if(dut.core.live[5] !== (c>=193)) $fatal(1,"halves valid c=%d",c);
                if(c>=193) begin
                    z=dut.incoming;
                    bitno=(c-193)%2;
                    if((^z)===1'bx || dut.core.ids[5][2:0]!==bitno[2:0] || dut.wr!==bitno[0])
                        $fatal(1,"half label f=%d c=%d",frame,c);
                    if(!bitno) which=z;
                    if(seen[z]!==0 || which!=z) $fatal(1,"split or repeated packet");
                    for(j=0;j<4;j=j+1)
                        if(dut.core.norm[16*j+:16]!==expected[8*z+j+4*bitno]) $fatal(1,"norm lane");
                    if(bitno) begin
                        for(j=0;j<8;j=j+1)
                            if(dut.wd[16*j+:16]!==expected[8*z+j]) $fatal(1,"combined packet");
                        if({dut.store,dut.bypass}===2'b10) ns=ns+1;
                        else if({dut.store,dut.bypass}===2'b01) nb=nb+1;
                        else $fatal(1,"packet routing");
                        seen[z]=1;
                    end
                end
                #1;
                if({busy,done}!=={(c!=320),(c==320)}) $fatal(1,"completion");
                @(negedge clk);
            end
            if(nr!=192 || nw!=64 || nb!=16 || ns!=48 || seen!=='1 || viewed!=='1)
                $fatal(1,"totals");
            nchange=0;
            for(i=0;i<512;i=i+1) begin
                if(ram.mem[1536+i]!==expected[i]) $fatal(1,"readback");
                if(frame[0]) begin
                    if(ram.mem[1536+i]!==last[i]) nchange=nchange+1;
                    if((ram.mem[1536+i]!==last[i]) !== (key(i/32)==15 && i%32>=24))
                        $fatal(1,"sensitivity");
                end
                last[i]=ram.mem[1536+i];
            end
            if(frame[0] && nchange!=8) $fatal(1,"last V response not observed");
            $display("FRAME %0d read=%0d written=%0d bypass=%0d stored=%0d last_V_destination_row=%0d pair_diff=%0d",
                     frame,nr,nw,nb,ns,key(15),nchange);
        end
        start=0;
        @(posedge clk); #1;
        if({busy,done,en,wr}!==0) $fatal(1,"idle");
        $display("PASS 8 directed frames");
        $finish;
    end
endmodule
