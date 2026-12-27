"""Fresh ablations. Run with the project interpreter; at most three vvp workers."""
import argparse,csv,json,itertools,subprocess,sys,os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from probe import probe,BASE,HERE,ROOT,order,time_model

CASES={}
def case(name,depth=16,**options):
    CASES[name]=dict(depth=depth,**options)

for depth in [16,12,8]:
    for q,pv in itertools.product(range(2),repeat=2):
        case(f'd{depth}'+('q' if q else '')+('p' if pv else ''),depth,q=q,pv=pv)
for l in ('half','pair','middle'):
    case(l,layout=l)
    case(l+'_natural',layout=l,natural=True)
    case('d8qpsl_'+l,8,q=1,pv=1,wave='stream',late=1,layout=l)
case('fallthrough',wave='wave-forward')
case('stream',wave='stream')
case('d8qpf',8,q=1,pv=1,wave='wave-forward')
case('d8qps',8,q=1,pv=1,wave='stream')
case('d8qpsl',8,q=1,pv=1,wave='stream',late=1)
case('d8qpf_pair',8,q=1,pv=1,wave='wave-forward',layout='pair')
case('d8qps_pair',8,q=1,pv=1,wave='stream',layout='pair')
case('d4qpsl_middle',4,q=1,pv=1,wave='stream',late=1,layout='middle')
case('middle_wide',8,q=1,pv=1,wave='stream',late=1,layout='middle',lanes=2,mode='wide',drop=11)
case('recip',4,recip=True)
case('recip_pair',4,q=1,pv=1,wave='stream',recip=True,layout='pair')
for n in (6,4):
    case('d%dqpsl'%n,n,q=1,pv=1,wave='stream',late=1)
    case('d%dqpsl_pair'%n,n,q=1,pv=1,wave='stream',late=1,layout='pair')
case('pair_two',8,q=1,pv=1,wave='stream',late=1,layout='pair',lanes=2)
case('pair_u10',8,q=1,pv=1,wave='stream',late=1,layout='pair',lanes=2,mode='curve10',drop=10)
case('pair_wide',8,q=1,pv=1,wave='stream',late=1,layout='pair',lanes=2,mode='wide',drop=11)
case('recip_u10',4,q=1,pv=1,wave='stream',recip=True,layout='pair',lanes=2,mode='curve10',drop=10)
case('recip_wide',4,q=1,pv=1,wave='stream',recip=True,layout='pair',lanes=2,mode='wide',drop=11)

def test(job):
    name,root,options=job
    opts=options.copy();d=root/name;d.mkdir()
    source=BASE
    flags=[]
    def build(script,*args):
        cmd=[sys.executable,'-B',str(script),*map(str,args)]
        with (d/'build.log').open('a') as log:
            log.write(' '.join(cmd)+'\n');log.flush()
            subprocess.run(cmd,cwd=HERE,stdout=log,stderr=subprocess.STDOUT,check=True)
    if 'lanes' in opts:
        source=d/'input'
        build(HERE.parent/'numeric/build.py','--out',source,'--lanes',opts.pop('lanes'),'--exp',opts.get('mode','base2'),'--drop',opts.get('drop',0))
    if opts.get('q'): flags.append('--q-forward')
    if opts.get('pv'): flags.append('--pv-forward')
    if opts.get('wave'):
        flags.append('--'+opts['wave']);opts['wave']=True
    if opts.pop('late',0):flags.append('--late-clamp')
    if opts.get('layout'):flags.extend(['--layout',opts['layout']])
    if opts.get('natural'):flags.append('--natural')
    build(HERE/'build.py','--out',d/'design','--src',source,'--stages','recip' if opts.get('recip') else opts['depth'],*flags)
    ids=(0,2,568,938,1072,1204,1230,1231) if name in ['d8qpsl_middle','middle_wide','d4qpsl_middle','d16','d8qp','half','pair','d8qpsl_pair','recip_pair','d4qpsl_pair','pair_two','pair_wide','pair_u10','recip_u10','recip_wide'] else (0,938)
    info=probe(d/'design',d/'evidence',ids=ids,**opts)
    with (d/'test.json').open('w') as f:json.dump(dict(ids=ids,options=opts),f)
    return dict(name=name,inputs=len(ids),**{k:v for k,v in info.items() if k!='id'})

def main():
    p=argparse.ArgumentParser()
    p.add_argument('dest',type=Path)
    p.add_argument('names',nargs='*')
    p.add_argument('--jobs',type=int,choices=[1,2,3],default=3)
    a=p.parse_args();root=a.dest.resolve();root.mkdir(parents=True,exist_ok=False)
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        jobs=[(n,root,CASES[n]) for n in a.names or CASES]
        rows=list(pool.map(test,jobs))
    with (root/'timing.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    print('PASS',len(rows),'configurations',sum(i['inputs'] for i in rows),'monitored frames')

if __name__=='__main__':main()
