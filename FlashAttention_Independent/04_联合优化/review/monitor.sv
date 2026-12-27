`timescale 1ns/1ps
// Directly sample the products feeding the physical 8x8 accumulator grid.
// No teacher or project checker is compiled. Canonical word addresses.
module inspect #(parameter PAIR=1);
  reg clk=0,rst_n=0,start=0;
  always #7 clk=~clk;
  wire busy,done,wr;
  wire [7:0] en;
  wire [87:0] addr;
  wire [127:0] wd,rd;
  // 1536 inputs, 512 expected outputs, 256 local P codes.
  reg [15:0] mem[0:2303];
`ifdef USE_DEFAULT
  flash_attention_top dut(
`else
  flash_attention_top #(.EXP_MODE(1)) dut(
`endif
    clk,rst_n,start,busy,done,11'd0,11'd512,11'd1024,11'd1536,wr,en,addr,wd,rd);
  wire [31:0] product[0:63];
  for(genvar i=0;i<8;i++) begin
    assign rd[16*i+:16]=en[i] && !wr ? mem[addr[11*i+:11]] : 16'hxxxx;
    for(genvar j=0;j<8;j++)
      assign product[i*8+j]=dut.core.array.lane[i].pe[j].prod;
  end
  reg [16383:0] hit;
  reg [1535:0] seen;
  integer issue[0:399];
  integer total,idx,cycle,i,j,p,k,t,a,b,d,token,dim,slot,adr,expect_cycle,pre,vec;
  integer nread,nwrite,nmac,nissue;
  reg [31:0] mul;
  reg [15:0] out0;
  string path;
  initial begin
    if(!$value$plusargs("PATH=%s",path)||!$value$plusargs("FRAMES=%d",total)||
       !$value$plusargs("EXPECT=%d",expect_cycle)) $fatal(1,"missing arguments");
    repeat(3) @(negedge clk);
    rst_n=1;
    for(vec=0;vec<total;vec++) begin
      $readmemh($sformatf("%s%0d.hex",path,vec),mem);
      for(i=0;i<2304;i++) if((^mem[i])===1'bx) $fatal(1,"stimulus missing");
      nread=0;nwrite=0;nmac=0;nissue=0;hit=0;seen=0;start=1;pre=-1;
      for(i=0;i<400;i++)issue[i]=-1;
      for(cycle=1;cycle<=expect_cycle;cycle++) begin
        @(posedge clk);
        if((^en)===1'bx || (^wr)===1'bx || (wr && !(&en)) ||
           (en!=0 && en!=255)) $fatal(1,"enable");
        if(en==255) begin
          if(!wr && cycle!=2+nread/8) $fatal(1,"read order");
          if(wr && (nread!=1536 || nwrite>=512)) $fatal(1,"write stage");
          for(i=0;i<8;i++) begin
            adr=addr[11*i+:11];
            if((^adr)===1'bx) $fatal(1,"address");
            if(wr) begin
              if(adr!==1536+nwrite || wd[16*i+:16]!==mem[adr])
                $fatal(1,"vector=%d word=%d got=%d exp=%d",vec,nwrite,wd[16*i+:16],mem[adr]);
              if(nwrite==0) begin out0=wd[16*i+:16];pre=cycle;end
              nwrite++;
            end else begin
              if(adr>=1536 || seen[adr]) $fatal(1,"read address");
              seen[adr]=1;nread++;
            end
          end
        end
        if(dut.core.array.fire) begin
          issue[cycle]=nissue;
          if(nissue>=256) $fatal(1,"issue overflow");
          nissue++;
        end
        if(cycle>1)for(i=0;i<8;i++)for(j=0;j<8;j++) begin
          t=cycle-1-i-j;
          p=(t>=1)? issue[t] : -1;
          if(dut.core.array.valid_q[i+j] !== (p>=0)) $fatal(1,"valid diagonal");
          if(p>=0) begin
            if(p<128) begin
              k=p%32;
              a=i+8*(p/64); b=j+8*((p/32)%2);
              mul=mem[a*32+k]*mem[512+b*32+k];
              slot=(a*16+b)*32+k;
            end else begin
              d=(p-128)/16; k=(p-128)%16;
              if(PAIR && d>=4) begin
                token=8+4*((d-4)/2)+2*(i/4)+i%2;
                dim=16*(d%2)+8*((i/2)%2)+j;
              end else begin
                token=8*(d/4)+i;dim=8*(d%4)+j;
              end
              mul=mem[2048+token*16+k]*mem[1024+k*32+dim];
              slot=8192+(token*32+dim)*16+k;
            end
            if(product[8*i+j]!==mul || hit[slot] || slot>=16384)
              $fatal(1,"MAC vec=%0d event=%0d PE=(%0d,%0d) got=%0d expected=%0d",vec,p,i,j,product[8*i+j],mul);
            hit[slot]=1;nmac++;
          end
        end
        #1;
        if(done!==(cycle==expect_cycle) || busy!==(cycle<expect_cycle)) $fatal(1,"busy/done");
        @(negedge clk);
        start=(cycle==100);
      end
      if(nread!=1536 || nwrite!=512 || nmac!=16384 || nissue!=256 ||
         !( &hit ) || !( &seen )) $fatal(1,"coverage");
      $display("PASS vector=%0d y0=%0d MACs=%0d issue=%0d first=%0d done=%0d",vec,out0,nmac,nissue,pre,cycle-1);
    end
    start=0;
    @(posedge clk); #1;
    if({done,busy,wr,en}!==0)$fatal(1,"idle");
    $finish;
  end
endmodule
