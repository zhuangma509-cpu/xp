"""Only diagnosed copies; replay unmodified cell records unless an explicit counterfactual is labelled."""
from observe import *
sys.path.insert(0,str(OLD/'physical'))
sys.path.insert(0,str(OLD/'recheck/timing'))
from micro import trial
from xrun import stamp
def tested(out,name,mode,source,sdf,lib=True,field='min'):
    f=out/(name+'.v'); f.write_text(source)
    s=None
    if sdf:
        s=out/(name+'.sdf');s.write_text(sdf)
    text=trial(out/name,mode,'micro',f,s,glbl=lib,field=field)
    assert 'Fatal:' not in text and 'WARNING:' not in text
    return text
def getcell(name,corner='fast'):
    f=MODELS/('post_time_fast.sdf' if corner=='fast' else 'post_time.sdf')
    header,table,last=sdfblocks(f)
    c='(CELL '+table[name]
    assert c in f.read_text() and c.count('(')==c.count(')')
    return header,c
def get_record(root,idx,c):
    a,q,e=load(root)
    raw=window(q,e,idx,c)
    assert list(raw[-1][1:])==q[idx,c]
    return a[idx],raw
def make_drive(events,base=None):
    def emit(v):
        if isinstance(v,str):return v
        return ''.join(v)
    track=events[0][0] if base is None else base
    lines=[]
    for t,*state in events:
        v=emit(state)
        assert len(v)==10 and set(v)<=set('10')
        lines.append(f"#{t-track}; {{ci,cy,di,s}}=10'b{v};")
        track=t
    return lines
def compose(cell,body,model='CARRY4',o='o',co='co',di='di',s='s',ci='ci',cy='cy',extra='',head=''):
    parent,scope,leaf=cell.split('/')
    assert parent=='core' and scope.startswith('math')
    return f"""`timescale 1ps/1ps
{head}
module micro; flash_attention_top dut(); endmodule
module flash_attention_top; slice core(); endmodule
module slice; branch {chr(92)}{scope} (); endmodule
module branch;
  reg ci,cy;reg [3:0] di,s;
  wire [3:0] o,co;
  {extra}
  {model} {chr(92)}{leaf} (.CI({ci}),.CYINIT({cy}),.DI({di}),.S({s}),.O({o}),.CO({co}));
  {body}
endmodule
"""
