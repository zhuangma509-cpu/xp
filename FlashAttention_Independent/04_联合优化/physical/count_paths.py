"""Screen direct counter feedback for short pulses using actual LUT INIT, pin order and SDF.
Only covers bit 1..5 direct truth tables, never a decision about the whole netlist.
"""
from pathlib import Path
import argparse,csv,re
from annotations import parser

def screen(models):
    code=(models/'post_time.v').read_text().split('module online\n')[1].split('endmodule',1)[0]
    lut={k:int(init,16) for init,k in re.findall(r"\.INIT\(\d+'h([a-fA-F0-9]+)\)\)\s+\\(\S+)\s+\(",code)}
    for corner in ('slow','fast'):
        sdf=parser.File(str(models.resolve()),corner,'native',full=False)
        for name in ('reads','returned'):
            for j in range(1,6):
                reg=f'core/{name}_reg[{j}]'
                gate=sdf.wire[reg+'/D'][0].rsplit('/',1)[0]
                if sdf.cell[gate]!=f'LUT{j+1}': continue
                init=lut[gate.split('/',1)[1]]
                wiring=[]
                for i in range(j+1):
                    pin=f'{gate}/I{i}'
                    wire=sdf.wire[pin][0]
                    m=re.fullmatch(r'core/'+name+r'_reg\[(\d)\]/Q',wire)
                    if not m: break
                    bit=int(m[1])
                    cq=sdf.cq(wire[:-2])//10
                    route=sdf.selected(pin)//10
                    arc=parser.value(sdf.arc[(gate,'I'+str(i),'O')],corner)//10
                    wiring.append((max(cq,100)+route,bit,i,arc))
                if sorted(w[1] for w in wiring)!=list(range(j+1)): continue
                def truth(n):
                    return (init>>sum(((n>>k)&1)<<i for _,k,i,_ in wiring))&1
                assert all(truth(n)==(((n+1)>>j)&1) for n in range(256))
                # At 2^j - 1 -> 2^j the feedback on bit j and the first falling lower bit
                # produce a pulse if these two transitions reach the LUT sufficiently closely.
                n=2**j-1
                order=sorted(wiring)
                flips=[]
                for t,k,i,arc in order:
                    prev=truth(n); n^=1<<k
                    if prev!=truth(n): flips.append((t,k,i,arc))
                assert len(flips)==2
                (a,ka,ia,u),(b,kb,ib,v)=flips
                dt=(b+v)-(a+u)
                flag=(b>a and 0<dt<min(v,50))
                yield dict(design=models.parent.name if models.name=='probe' else models.name,corner=corner,
                    counter=name,bit=j,from_count=2**j-1,gate=gate,init=hex(init),
                    first_input=ia,second_input=ib,a_ps=a,b_ps=b,first_arc_ps=u,second_arc_ps=v,
                    projected_gap_ps=dt,screened=int(flag))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('models',type=Path,nargs='+')
    args=p.parse_args()
    with args.out.open('x') as f:
        rows=[r for model in args.models for r in screen(model)]
        writer=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        if row['screened']: print(row)
