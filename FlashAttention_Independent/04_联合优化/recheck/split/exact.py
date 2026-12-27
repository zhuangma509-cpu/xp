"""Restore the same BASE2 algorithm as exact320. Keep split scheduling,
feedback banking, four lanes and early packing unchanged from fast.
"""
from pathlib import Path
import shutil
R=Path(__file__).resolve().parent
src=R/'../../results/exact320/design/rtl'
out=R/'exact/design'
shutil.copytree(R/'fast/design',out)
for name in ['opt_exp_lane.v','div.sv','exp_rom_base2.v']:
    shutil.copyfile(src/name,out/'rtl'/name)
p=out/'rtl/direct4.sv'
s=p.read_text()
old=(src/'direct4.sv').read_text()
a=s.index(' wire [15:0] a_code;')
z=s.index(' wire [18:0] sum;',a)
s=s[:a]+''' wire [15:0] a;
'''+s[z:]
s=s.replace('.alpha(a_code)','.alpha(a)')
a=s.index(' reg [18:0] d0')
z=s.index(' always @(posedge clk) begin\n   if(!run) pvalid<=0;',a)
s=s[:a]+old[old.index(' reg [18:0] d0'):old.index(' wire invready')]+s[z:]
a=s.index(' // QK still uses')
z=s.index(' reg [DEPTH-1:0] fvalid',a)
s=s[:a]+''' // BASE2 stores full PV sums. 8*32768*65535 < 2^34.
 reg [295:0] first[0:DEPTH-1],second[0:DEPTH-1];
`ifndef SYNTHESIS
 for(j=0;j<8;j=j+1) begin:storage_lane
   always @(posedge clk) if(run && pop && tag[4]) begin
     if((^result[37*j+:37])===1'bx || result[37*j+:37]>37'd17179607040)
       $fatal(1,"PV block out of range, lane=%0d",j);
   end
 end
`endif
'''+s[z:]
s=s.replace('[put]<=compact','[put]<=result')
a=s.index(' for(j=0;j<LANES;j=j+1) begin:math')
z=s.index(' integer kpipe;',a)
s=s[:a]+''' for(j=0;j<LANES;j=j+1) begin:math
   reg [50:0] scaled;
   reg [34:0] addend,u;
   satdiv unit(.clk(clk),.ce(ce),.u(u),.d(d2),.y(norm[16*j+:16]));
   assign merged[35*j+:35]=u;
   wire [2:0] col=part*4+j;
   always @(posedge clk) if(ce) begin
     scaled<=first[slot][37*col+:35]*alpha[r];
     addend<=pv_match ? result[37*j+:35] : second[slot][37*col+:35];
     u<=addend+scaled[50:15]+(scaled[14] && (scaled[15] || |scaled[13:0]));
   end
 end
'''+s[z:]
p.write_text(s[:s.index('endmodule')+len('endmodule')]+'\n')
