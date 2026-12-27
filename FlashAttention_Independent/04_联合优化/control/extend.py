"""Isolated changes to a byte-verified joint core. Never patch a checkpoint in place."""
import json,shutil,argparse
from memory import one
from ooc import P,mark,B,SOURCES
from bench import test,schedule
def equal(s):
    s=one(s,' for(j=0;j<LANES;j=j+1) begin:math', ''' wire [99:0] lane_c;
 wire [139:0] fixed_u;
 wire [20:0] fixed_d;
 equal_fix unify(.c(lane_c),.d(d2),.u(fixed_u),.den(fixed_d));
 for(j=0;j<LANES;j=j+1) begin:math''')
    s=one(s,"   wire [34:0] u={c,{DROP{1'b0}}};",'''   assign lane_c[j*25+:25]=c;
   wire [34:0] u=fixed_u[j*35+:35];''')
    s=one(s,'.u(u),.d(d2),.y(norm[16*j+:16])','.u(u),.d(fixed_d),.y(norm[16*j+:16])')
    return s+'\n'+(P/'numeric/equal.sv').read_text()
def short(s):
    # On beat 194 the final scheduled SRAM response and first *non-final* write
    # coexist. Previous request data is already captured by the interface.
    for before,after in [('reg [5:0] live;', 'reg [4:0] live;'),('ids[0:5]','ids[0:4]'),
       ('kpipe<=5','kpipe<=4'),('live[4:0],take','live[3:0],take'),
       ('4 stages of exact division','3 stages of exact division'),
       ("if({allow,reads,rsp_valid,wr}!=={1'b1,8'd192,1'b0,1'b1})",
        """if({allow,reads,wr}!=={1'b1,8'd192,1'b1} ||
      (rsp_valid!==1'b0 && {rsp_valid,returned,rsp_kind,rsp_line,target}!=={1'b1,8'd191,2'd2,6'd63,6'd0}))""")]:
        s=one(s,before,after)
    assert s.count('ids[5]')==s.count('live[5]')+1==3
    return s.replace('live[5]','live[4]').replace('ids[5]','ids[4]')
def extend(name,parent,eq=False,nr3=False,guard=False,target=None,smoke=True):
    root=target or P/'results';a=root/parent;b=root/name
    raw=json.loads((a/'config.json').read_text());assert raw['sha256']==mark(a/'design')
    cfg=raw['recipe']; assert cfg['phys']=='vdic' and 'nr' in cfg['mem']
    b.mkdir()
    d=b/'design';d.mkdir();(d/'rtl').mkdir()
    for f in SOURCES+['synth.f','design.xdc']:shutil.copyfile(a/'design'/f,d/f)
    s=(d/'rtl/direct4.sv').read_text()
    if eq or guard:
        assert eq!=guard
        assert cfg['mode']=='wide'
        if eq:s=equal(s)
        if guard:
            t=d/'rtl/div.sv'
            z=one(t.read_text(),"    wire up=!guard_r[21] && ((|guard_r) || bits[16][0]);","""    // Wide only. D=16*65535 certifies 16 equal QK scores.
    // There |2*rem-D| <= 4096 on an exact half, >=126974 otherwise.
    // The detector deliberately covers [-8192,8191] to use a common prefix.
    wire full_tie=(den[16]==21'd1048560) &&
                  ((~|guard_r[21:13]) || (&guard_r[21:13]));
    wire up=full_tie ? bits[16][0] : (!guard_r[21] && ((|guard_r) || bits[16][0]));""")
            t.write_text(z.replace('// Exact unsigned division: (2*U)/D, RNE and clamp after rounding.', '// Wide with exact equal-score tie recovery, RNE and clamp.'))

        cfg['mode']='wide_eq'
        t=d/'rtl/course381.sv'
        t.write_text(one(t.read_text(),'#(parameter EXP_MODE=0)','#(parameter EXP_MODE=1)'))
    if nr3:
        assert cfg['stages']==4
        s=short(s)
        t=d/'rtl/div.sv'
        t.write_text(one(t.read_text(),"PIPE_END=16'h8888","PIPE_END=16'h8410"))
        cfg['stages']=3
    (d/'rtl/direct4.sv').write_text(s)
    first=raw['first']-int(nr3);order=raw['order']; n=schedule(first,order)[1][-1]
    cfg.update(name=name,parent=parent,expect=n,correction='guard' if guard else 'pre' if eq else 'none')
    (b/'config.json').write_text(json.dumps(dict(recipe=cfg,sha256=mark(d),first=first,order=order,cycles=n),indent=2,ensure_ascii=False))
    if smoke:test(name,cfg['mode'],first,'smoke',order,2)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('name');ap.add_argument('parent')
    ap.add_argument('--eq',action='store_true');ap.add_argument('--nr3',action='store_true')
    ap.add_argument('--guard',action='store_true')
    extend(**vars(ap.parse_args()))
