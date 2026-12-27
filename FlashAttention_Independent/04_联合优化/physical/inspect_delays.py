"""Audit switch timings on instrumented netlist subsets. Report gaps instead of assuming coverage."""
from pathlib import Path
from collections import Counter,defaultdict
from bisect import bisect_left
import argparse,json,csv
from annotations import parser,PARSER
from xrun import stamp

def save(out,name,head,rows):
    with (out/name).open('x') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(head);writer.writerows(rows)

def tracks(path):
    data=defaultdict(list)
    before={}
    for row in path.open():
        tag,time,pin,val=row.split()
        time=int(time)
        if tag=='B':
            assert time==545000
            before[pin]=val
        elif time>545000:
            assert pin in before,pin
            prev=data[pin][-1][-1] if data[pin] else before[pin]
            if val!=prev:
                data[pin].append((time,prev,val))
    return before,data

def classify(src,dst,raw,side,rec):
    want=(parser.value(raw,side,int(rec[2]=='0')))/10
    obs=dst[0]-rec[0] if dst else None
    status='missing' if obs is None else 'match' if abs(obs-want)<1 else 'different'
    return want,obs,status

def audit(root,mode,full,out):
    trial=root/mode
    side=mode.split('-')[0]
    f=parser.File(str(root),side,'native',full=False)
    before,data=tracks(trial/'events.txt')
    snapshots=(full/'samples.txt').read_text().splitlines()
    through=int(snapshots[-1].split()[1])
    end=min(through,5555000)
    out.mkdir(parents=True)
    stamp(out,[Path(__file__),PARSER/'sdf_audit.py',root/'inputs.sha256',trial/'events.txt',
               trial/'samples.txt',full/'samples.txt',f.path])
    stats=dict(probes=len(before),before_unknown=sum(v not in ('0','1') for v in before.values()),
               prefix_end_ps=end)
    # Count only known-to-known changes before the last common observation.
    # Keep startup and X transitions for diagnosis, not for delay matching.
    cq=[]
    for cell,kind in f.cell.items():
        if kind not in ('FDRE','FDSE'): continue
        q=cell+'/Q'
        if q not in before: continue
        for t,a,b in data[q]:
            if t>end or a not in ('0','1') or b not in ('0','1'): continue
            obs=(t-175000)%14000
            want=parser.value(f.arc[(cell,'C','Q')],side,int(b=='0'))/10
            cq.append([cell,t,a,b,want,obs,'match' if abs(obs-want)<1 else 'different'])
    save(out,'cq.csv',['cell','t_ps','prev','next','sdf_ps','actual_ps','result'],cq)
    stats.update(cq_toggles=len(cq),cq_cells=len({x[0] for x in cq}),cq_count=Counter(row[-1] for row in cq),
                 cq_diff=Counter(f'{row[-3]}->{row[-2]}' for row in cq if row[-1]=='different'))
    # Compare only isolated direct transitions, e.g. no other source event inside 5 ns or the longest arc plus 2 ns, whichever is longer.
    # The SDF target must lie wholly within the observed interval.
    links=[];tapped=0
    for dst,(src,delay) in f.wire.items():
        if src not in before or dst not in before: continue
        tapped+=1
        window=max(5000,max(delay)//10+2000)
        for k,(t,a,b) in enumerate(data[src]):
            if t+window>end or a not in ('0','1') or b not in ('0','1'): continue
            if k>0 and t-data[src][k-1][0]<window: continue
            if k+1<len(data[src]) and data[src][k+1][0]-t<window: continue
            start=bisect_left(data[dst],(t,))
            stop=bisect_left(data[dst],(t+window+1,))
            hits=[e for e in data[dst][start:stop] if e[1:]==(a,b)]
            selected=hits[0] if len(hits)==1 else None
            exp,actual,status=classify(src,selected,delay,side,(t,a,b))
            links.append([src,dst,t,a,b,exp,actual,status])
    save(out,'wires.csv',['src','dst','time_ps','prev','next','sdf_ps','actual_ps','result'],links)
    stats.update(wires_total=len(f.wire),wires_tapped=tapped,wires_tested=len({r[1] for r in links}),
                 wire_checks=len(links),wire_count=Counter(r[-1] for r in links))
    order=[]
    for key,records in data.items():
        for t,a,b in records:
            if t<=end and b in ('x','z'):
                cell,pin=key.rsplit('/',1)
                order.append((t,key,a,b,f.cell.get(cell,'top')))
    order.sort()
    save(out,'x.csv',['t_ps','pin','from','to','kind'],order)
    stats['x_events']=len(order)
    stats['first_x']=order[:5]
    # Preserve all input and output transitions on the cells with a new unknown.
    selected={x[1].rsplit('/',1)[0] for x in order}
    raw=[]
    for pin,v in before.items():
        if pin.rsplit('/',1)[0] in selected:
            raw.append((545000,pin,'-',v))
            raw.extend((t,pin,a,b) for t,a,b in data[pin] if t<=end)
    save(out,'incidents.csv',['t_ps','pin','from','to'],sorted(raw))
    (out/'details.json').write_text(json.dumps(stats,indent=2)+'\n')
    print(mode,stats,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('mode')
    p.add_argument('full',type=Path)
    p.add_argument('out',type=Path)
    args=p.parse_args()
    audit(args.root.resolve(),args.mode,args.full.resolve(),args.out.resolve())
