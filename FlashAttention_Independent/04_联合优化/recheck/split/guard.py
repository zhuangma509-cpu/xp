"""Fork fast with guard6's 22-bit six-stage divider and registered output packet."""
from pathlib import Path
import shutil
root=Path(__file__).resolve().parent
new=root/'guard'/'design'
shutil.copytree(root/'fast'/'design',new)
shutil.copyfile(root/'../../results/guard6/design/rtl/div.sv',new/'rtl/div.sv')
p=new/'rtl/direct4.sv'
s=p.read_text().replace(' wire pipe_valid;',' reg pipe_valid;').replace(' reg [5:0] live;',' reg [7:0] live;')
s=s.replace('4 stages of exact division','6 stages of exact division').replace('ids[0:5]','ids[0:7]')
s=s.replace(' reg [63:0] low_half;',""" reg [127:0] packdata;
 reg [5:0] dst;""")
a=s.index(' // First half was captured')
z=s.index('`ifndef SYNTHESIS',a)
s=s[:a]+''' assign wd=packdata;
 assign target=dst;
'''+s[z:]
s=s.replace("   if(low_valid!==1'b1 || target!==low_dst || offer!==1'b1 ||","   if(offer!==1'b1 ||")
s=s.replace('     live<=0;', '     pipe_valid<=0; live<=0;').replace('live[4:0],take','live[6:0],take').replace('kpipe<=5','kpipe<=7')
a=s.index('     if(live[5]')
z=s.index('`endif',a)
s=s[:a]+'''     pipe_valid<=live[7] && ids[7][2:0]==LAST;
     if(live[7]) begin
       dst<=ids[7][8:3];
       packdata[ids[7][0]*64+:64]<=norm;
     end
`ifndef SYNTHESIS
     if(LANES!=4 || d2>21'd1048576 && live[1]) $fatal(1,"unsupported packing mode");
     if(live[7] && ids[7][0] && (low_valid!==1'b1 || ids[7][8:3]!==low_dst))
       $fatal(1,"packet halves");
     low_valid<=live[7] && !ids[7][0];
     low_dst<=ids[7][8:3];
'''+s[z:]
p.write_text(s)
