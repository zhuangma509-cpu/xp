"""Delay calibration on a pure combinational model. Native lane-1 arc numbers via SDF versus Verilog specify."""
from matrix import *
def prepare(out,name,fb=False):
    src=(P/'plain.v').read_text()
    src=src.replace('module comb','`celldefine\nmodule comb').replace('module scalar','`endcelldefine\nmodule scalar')
    src=src.replace('  wire c1=s[0]', '  wire c1=s[0]')
    if fb:
        a=src.index('  wire c1=');b=src.index('  specify')
        src=src[:a]+'''  wire [3:0] carry, prev;
  assign prev={carry[2:0],ci};
  assign carry=di ^ (s & (di ^ prev));
  assign y=prev ^ s;
'''+src[b:]
    src+='\nmodule main; experiment dut(); endmodule\n'
    head,table,top=sdf_blocks()
    original=table[joined(1,'last2')]
    c=original.replace('"CARRY4"','"comb"').replace(' CI ',' ci ').replace(' O[',' y[').replace(' S[',' s[').replace(' DI[',' di[')
    sdf='\n(CELL '.join([head.replace('"flash_attention_top"','"experiment"')]+[re.sub(r'\(INSTANCE [^)]+\)','(INSTANCE '+k+')',c) for k in ('a','b')])+'\n)\n'
    if name=='measured':
        src=re.sub(r'\(\d+,\d+\);',lambda m:'(334,334);' if m[0] in ('(222,222);','(334,334);') else '(400,400);' if m[0] in ('(223,223);','(205,205);','(400,400);') else m[0],src)
        sdf=None
    elif name=='measured_direct':
        sdf=sdf.replace('222.0','334.0').replace('223.0','400.0').replace('205.0','400.0')
    elif name=='legacy':
        sdf=None
    elif name=='bare':
        src=src.replace('specparam PATHPULSE$=50;','specparam PATHPULSE$=0;')
        src=re.sub(r'\(\d+,\d+\);',r'(0,0);',src)
    path=out/(name+'.v');path.write_text(src)
    sf=out/(name+'.sdf') if sdf else None
    if sdf:sf.write_text(sdf)
    return path,sf
def main(out):
    out.mkdir()
    stamp(out,[Path(__file__),P/'plain.v',P/'matrix.py',P/'micro.py',M/'post_time.sdf'])
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow('variant whole_end split_end scalar_end init_errors whole_errors split_errors scalar_errors mismatch_66'.split())
        for name,fb in [('sdf',False),('feedback',True),('measured',False),('measured_direct',False),('bare',True),('legacy',True)]:
            v,sdf=prepare(out,name,fb)
            sim=trial(out/name,'paired','main',v,sdf,False)
            base=next(l.split()[2:] for l in sim.splitlines() if l.startswith('FIRST '))
            bad=[l.split() for l in sim.splitlines() if l.startswith('BAD_END ')]
            obs={(int(l[1]),int(l[2])) for l in bad if l[4]!='0100'}
            pred={(a,b) for a in range(1,101) for b in range(1,121) if a+b<66}
            row=[name,*base,sim.count('BAD_INIT '),sum(l[3]!='0100' for l in bad),len(obs),sum(l[5]!='0' for l in bad),len(obs^pred)]
            print(row,flush=True); w.writerow(row);f.flush()
    print(datetime.datetime.now())
if __name__=='__main__': main(P/sys.argv[1])
