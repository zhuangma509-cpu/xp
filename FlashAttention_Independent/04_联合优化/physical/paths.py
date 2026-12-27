"""Summarize distributions across the 50 setup and 20 hold paths in each actual report."""
from pathlib import Path
import re,csv,hashlib,sys
from collections import Counter
from build import HERE
R=HERE.parents[1]
N=R/'02_数值计算'
HIST={'B8':R.parent/'work/nz/fa_verify/physical/sync350','B2':R/'01_体系结构/physical/rtl2',
      'C8':N/'exp/results/ooc','U8':N/'fixed/results/u10/ooc','CU8':N/'fixed/results/curve10_u10/ooc'}
def breakdowns(z):
    return ' '.join(f'{k}={v}' for k,v in Counter(z).most_common())
def category(pin):
    if pin.startswith('sram_'): return pin.split('[')[0]
    for name in ['denom_reg','requested_reg','reads_reg','pending_write_reg','meta_reg','weights_reg','result_reg']:
        if name in pin: return name
    if pin.startswith('core/'):
        key=pin.split('/')[1].split('[')[0]
        return key.split('_reg')[0]
    return 'top'
def row(name,path):
    raw=path.read_text()
    paths=re.split(r'(?m)^Slack ',raw)[1:]
    assert len(paths)==(50 if '_max' in path.name else 20)
    signals=[re.search(r'Source:\s+(\S+).*?Destination:\s+(\S+)',s,re.S).groups() for s in paths]
    w=paths[0]
    netlist=re.findall(r'net \(fo=(\d+), routed\)\s+([\d.]+)\s+[\d.]+\s+(\S+)',w)
    p=max(netlist,key=lambda x:int(x[0]),default=['','',''])
    data=re.search(r'Data Path Delay:\s+([.\d]+)ns.*?logic\s+([.\d]+)ns.*?route\s+([.\d]+)ns \(([.\d]+)%',w)
    return dict(core=name,check='setup' if 'max' in path.name else 'hold',paths=len(paths),
        src=signals[0][0],dst=signals[0][1],slack_ns=re.search(r':\s+([-\d.]+)ns',w)[1],
        delay_ns=data[1],logic_ns=data[2],route_ns=data[3],route_pct=data[4],
        levels=re.search(r'Logic Levels:\s+(\d+)',w)[1],peak_routed_fo=p[0],peak_fo_net=p[2],
        incoming=sum(bool(re.search(r'\s+incoming\[',s)) for s in paths),
        src_count=breakdowns(category(a) for a,b in signals),dst_count=breakdowns(category(b) for a,b in signals),
        hash=hashlib.sha256(path.read_bytes()).hexdigest())
def main():
    designs={**HIST,**{n:HERE.parent/'results'/n/'ooc' for n in sys.argv[2:]}}
    rows=[]
    for name,path in designs.items():
        for t in ['max','min']:
            v=row(name,path/'reopen'/f'route_paths_{t}.rpt')
            fo=[l for l in (path/'reopen/fanout.rpt').read_text().splitlines() if re.search(r'^\| [^ ]+\s*\|\s*\d+\s*\|',l)]
            v['max_fanout_net'],v['max_fanout']=[s.strip() for s in fo[0].split('|')[1:3]]
            rows.append(v)
            print(name,t,v['slack_ns'],v['dst_count'],v['incoming'],v['peak_routed_fo'],v['peak_fo_net'])
    with Path(sys.argv[1]).open('x') as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
if __name__=='__main__': main()
