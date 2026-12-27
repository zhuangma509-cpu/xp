"""Retire the current high half and a registered low half on the same output beat.
Only fixed, full-dense, always-granted four-lane variants with a fourth divider stage.
"""
from pathlib import Path
from ooc import P,mark,SOURCES
from memory import one
from bench import schedule,test
import json,shutil,sys,argparse
def early(name,parent,narrow=False,target=None,smoke=True):
    root=target or P/'results';a=root/parent;b=root/name
    raw=json.loads((a/'config.json').read_text()); par=raw['recipe']
    assert raw['sha256']==mark(a/'design') and parent in ['guard4','exact321']
    assert par['phys']=='vdic' and par['stages']==4 and raw['first']==195
    b.mkdir()
    d=b/'design';d.mkdir();(d/'rtl').mkdir()
    for f in SOURCES+['synth.f','design.xdc']:shutil.copyfile(a/'design'/f,d/f)
    # Use a single source to drive each net, after declaring it with its final width.
    f=d/'rtl/direct4.sv'
    s=f.read_text()
    s=one(s,' assign rhs_odd=odd_read;\n','')
    s=one(s,' wire [127:0] odd_read=odd_bank[kidx[5:1]];', ''' wire [127:0] odd_read=odd_bank[kidx[5:1]];
 assign rhs_odd=odd_read;''')
    s=one(s,' reg pipe_valid;',' wire pipe_valid;')
    s=one(s,' reg [5:0] dst;\n reg [127:0] packdata;',''' reg [63:0] low_half;
`ifndef SYNTHESIS
 reg [5:0] low_dst;
 reg low_valid;
`endif''')
    s=one(s,' assign wd=packdata;\n assign target=dst;',""" // First half was captured one cycle earlier. Forward final RNE directly.
 assign wd={norm,low_half};
 assign target=ids[5][8:3];
 assign pipe_valid=live[5] && ids[5][2:0]==LAST;""")
    s=one(s,"if({allow,reads,rsp_valid,wr}!=={1'b1,8'd192,1'b0,1'b1})",
        """if(low_valid!==1'b1 || target!==low_dst || {allow,reads,wr}!=={1'b1,8'd192,1'b1} ||
      (rsp_valid!==1'b0 && {rsp_valid,returned,rsp_kind,rsp_line,target}!=={1'b1,8'd191,2'd2,6'd63,6'd0}))""")
    s=one(s,'if(!run) begin pipe_valid<=0; live<=0; end','''if(!run) begin
     live<=0;
`ifndef SYNTHESIS
     low_valid<=0;
`endif
   end''')
    a1=s.index('     pipe_valid<=copy_go')
    a2=s.index('   end\n end\nendmodule',a1)
    s=s[:a1]+'''     if(live[5] && !ids[5][0]) low_half<=norm;
`ifndef SYNTHESIS
     if(copy_go || LANES!=4 || shortcut!=0 || d2>21'd1048576 && live[1])
        $fatal(1,"unsupported early pack mode");
     low_valid<=live[5] && !ids[5][0];
     low_dst<=ids[5][8:3];
`endif
'''+s[a2:]
    f.write_text(s)
    if narrow:
        f=d/'rtl/div.sv';s=f.read_text()
        for x,y in [('signed 22 bits so the carry beyond bit 21','signed 21 bits for D<=2^20 so the carry beyond bit 20'),
                    ("{2'd0,n[35:16]}","{1'b0,n[35:16]}"),('residue[i][20:0]','residue[i][19:0]'),
                    ('residue[16][20:0]','residue[16][19:0]'),('[21:0]','[20:0]'),
                    ('[21:13]','[20:13]'),('[21]','[20]'),("{1'b0,den[i]}",'den[i]'),
                    ("{1'b0,den[16]}",'den[16]'),('{22{sub','{21{sub')]:
            s=s.replace(x,y)
        f.write_text(s)
    first=194;order=raw['order'];n=schedule(first,order)[1][-1];assert n==320
    par.update(name=name,parent=parent,expect=n,early_pack=True,residue=21 if narrow else 22)
    (b/'config.json').write_text(json.dumps(dict(recipe=par,sha256=mark(d),first=first,order=order,cycles=n),indent=2,ensure_ascii=False))
    if smoke:test(name,par['mode'],first,'smoke',order,2)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('name');ap.add_argument('parent');ap.add_argument('--narrow',action='store_true')
    early(**vars(ap.parse_args()))
