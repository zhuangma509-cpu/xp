"""Engineering-only host cross-check. Run with project python3 -B, no optimization."""
import collections, csv, datetime, gzip, hashlib, json, os, pathlib, re, resource, shutil, subprocess, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ENG=HERE.parent
ROOT=ENG.parent.parent
MAN=ENG.parent/'03_候选冻结/MANIFEST.sha256'
MANHASH='600c87b2cb1eeec3ac54d4a6ebab1af2ae789d5aa20867675ff383225beef1ad'
BATCH=(0,147,2,1204,1232)
IDS=BATCH+(569,)
def sha(data): return hashlib.sha256(data).hexdigest()
def put(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def csvfile(path,rows):
    with path.open('w') as file:
        w=csv.DictWriter(file,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def rel(path): return os.path.relpath(path,ROOT)
def archive(p):
    with p.open('rb') as f,(p.parent/(p.name+'.gz')).open('xb') as dest:
        with gzip.GzipFile(filename='',fileobj=dest,mode='wb',mtime=0,compresslevel=3) as g:
            shutil.copyfileobj(f,g)
    p.unlink()
class Frozen:
    def __init__(self,tag):
        self.tag=tag
        core,kind,period=tag.split('_')
        self.c={'guard6':323,'guard307':307}[core]
        self.stream=kind=='overlap'
        assert period=='12' and kind in ('orig','overlap')
        raw=MAN.read_bytes()
        assert sha(raw)==MANHASH
        self.manifest={p:h for h,p in (line.split('  ',1) for line in raw.decode().splitlines())}
        self.seen={rel(MAN):MANHASH}
        for name in self.manifest:
            if name.startswith(('../fpga/.local/bin/','../fpga/.local/tools/usr/')) and (
                name.endswith(('/iverilog','/vvp')) or '/ivl/' in name):
                self.locked(ROOT/name)
        for exe in ('iverilog','vvp'):
            assert Path(shutil.which(exe))==ROOT.parent/'fpga/.local/bin'/exe
        plan=json.loads(self.locked(ENG/'physical/plan.json'))
        point=plan['cores'][core]
        entry=json.loads(self.locked(ENG/'rtl/candidates.json'))[core]
        assert (entry['design'],entry['model'],entry['cycles'],entry['exp_mode'])==(point['src'],'wide_eq',self.c,1)
        xdc=plan['constraints']['12']
        assert sha(self.locked(ROOT/xdc['src']))==xdc['sha256']
        src=ROOT/point['src']
        order=self.locked(src/'synth.f').decode().splitlines()
        assert len(order)==9 and order==point['order']
        self.sources=[src/p for p in order]
        h=[sha(self.locked(p)) for p in self.sources]
        assert dict(zip(order,h))==point['hashes']==entry['sources']
        self.nine=sha(b''.join(map(bytes.fromhex,h)))
        assert self.nine==entry['rtl_sha256']==point['nine']
        shell=plan['shells'][kind]
        self.sources.append(ROOT/shell['src'])
        assert sha(self.locked(self.sources[-1]))==shell['sha256']
        self.fixture=ENG/'native/fixtures'/tag
        cfg=json.loads(self.locked(self.fixture/'config.json'))
        assert cfg['tag']==tag and cfg['cycles']==self.c and cfg['nine_sources']==self.nine and cfg['EXP_MODE']==1
        assert cfg['files']=={str(p):self.seen[rel(p)] for p in self.sources}
        self.w=cfg['writes']
        assert len(set(self.w))==64 and sorted(self.w)==self.w and self.w[-1]==self.c and self.w[0]>193
        self.wp={t:j for j,t in enumerate(self.w)}
        d=ENG/'rtl/dev_input'
        ids=json.loads(self.locked(d/'identity.json'))
        def frames(key,n):
            data=self.locked(d/(key+'.u16be'))
            assert len(data)==n*1241*2 and sha(data)==ids['sha256'][key]
            ans={}
            for k in IDS:
                b=data[2*k*n:2*(k+1)*n]
                assert sha(b)==ids['frames'][k][key]
                ans[k]=[int.from_bytes(b[i:i+2],'big') for i in range(0,len(b),2)]
            return ans
        self.x=frames('qkv',1536); self.y=frames('wide_eq',512)
        def words(name):return [int(v,16) for v in self.locked(self.fixture/name).split()]
        assert words('input.mem')==sum((self.x[j] for j in (0,147,2,569,1232)),[])
        assert words('expected.mem')==sum((self.y[j] for j in (0,147,2,1232)),[])
        assert self.locked(self.fixture/'plan.txt').decode().splitlines()==['5','0 0','147 0','2 0','569 127','1232 0']
        self.addr={}
        for row in self.locked(self.fixture/'expected_bus.txt').decode().splitlines():
            i,k,t,wr,en,a,y=row.split()
            if int(i): continue
            t=int(t);a=int(a,16)
            assert en=='ff' and int(wr)==(t in self.wp) and t not in self.addr
            self.addr[t]=a
        assert sorted(self.addr)==list(range(2,194))+self.w
        assert sorted((self.addr[t]>>(11*j))&2047 for t in range(2,194) for j in range(8))==list(range(1536))
        for t,j in self.wp.items(): assert self.addr[t]==sum((1536+8*j+k)<<(11*k) for k in range(8))
        self.frozen_requests=[line.split() for line in self.locked(self.fixture/'host.mem').decode().splitlines()]
        self.frozen_samples=self.locked(self.fixture/'rtl/samples.txt').decode().splitlines()
        assert len(self.frozen_samples)==2*len(self.frozen_requests)
    def locked(self,p):
        data=p.read_bytes();k=rel(p)
        assert sha(data)==self.manifest[k],k
        self.seen[k]=sha(data)
        return data
    def recheck(self):
        for p,d in self.seen.items():assert sha((ROOT/p).read_bytes())==d,p

class Traffic:
    def __init__(self,f):
        self.f=f; self.c=f.c; self.req=[]; self.plan=[]; self.generate()
    def step(self,addr=0,*,rst=1,s=0,en=0,we=0,d=0):
        self.req.append((rst,s,en,we,addr,d))
    def rd(self,j,**kw):
        self.step(1536+j,en=1,**kw)
    def wr(self,k,i,**kw):
        self.step(i,en=1,we=1,d=self.f.x[k][i],**kw)
    def load(self,k):
        for i in range(1536):self.wr(k,i)
    def begin(self,name,ids,**params):
        if self.plan:self.plan[-1]['end']=len(self.req)
        self.step(rst=0)
        self.plan.append(dict(name=name,offset=len(self.req),ids=ids,**params))
    def one(self,k,peak=False):
        self.load(k)
        for t in range(1,self.c+1):
            if t==self.c and peak:self.rd(0)
            else:self.step(s=int(t==1))
        for j in range(int(peak),512):self.rd(j)
    def flow(self,mode,n):
        peak=mode=='peak'
        ids=BATCH[:n]
        self.begin(mode+str(n),ids,mode=mode)
        prev=512
        for i,k in enumerate(ids):
            self.load(k)
            for t in range(1,self.c+1):
                if prev<512:self.rd(prev,s=int(t==1));prev+=1
                elif t==self.c and peak:self.rd(0)
                else:self.step(s=int(t==1))
            prev=513-self.c if self.f.stream and i<n-1 else 512
            for j in range(int(peak),prev):self.rd(j)
    def budget(self,name,b,skip,*,strict=False,probes=False):
        c=self.c; m=513-c+b; skip=set(skip)
        assert m<=512 and all(1<=v<c for v in skip)
        miss=len(skip)>b
        self.begin(name,[0,147]+([2] if miss else []),prefix=m,budget=b,strict=strict,
                   dropped=sorted(skip),must_lock=miss,probes=probes)
        self.load(0)
        for t in range(1,c+1):
            if t==c and not strict:self.rd(0)
            else:self.step(s=int(t==1))
        for j in range(int(not strict),m):self.rd(j)
        self.load(147)
        j=m
        for t in range(1,c):
            s=int(t==1 or probes and t in (2,self.f.w[0]))
            if t in skip:
                if probes and t%3==1:self.wr(2,0,s=s)
                elif probes and t%3==2:self.rd((j+1)%512,s=s)
                else:self.step(1536+j%512,s=s)  # no host_en, ready may be 1
            elif j<512:self.rd(j,s=s);j+=1
            else:self.step(s=s)
        if miss:
            assert j<512
            self.rd(j)
            for r in range(16):
                self.rd(j);self.wr(2,r)
            self.step(rst=0,s=1,en=1,we=1)
            self.rd(0)
            self.one(2,True)
        else:
            assert j==512
            if strict:self.step()
            else:self.rd(0)
            for j in range(int(not strict),512):self.rd(j)
    def generate(self):
        c=self.c
        self.plan.append(dict(name='native',offset=0,ids=[569,0,147,2,1232]))
        for row in self.f.frozen_requests:
            self.req.append(tuple(int(v,16) for v in row[:6]))
        for mode in (('strict','peak') if self.f.stream else ('sequential',)):
            for n in (1,5):self.flow(mode,n)
        self.begin('retry',[0])
        self.load(0)
        for t in range(1,c+1):
            s=int(t in (1,2,65,self.f.w[0],c))
            if t in (1,2,65):self.wr(147,t,s=s)
            elif t in (self.f.w[0],c-1):self.rd(0,s=s)
            elif t==c:self.rd(1,s=s)
            else:self.step(s=s)
        if self.f.stream:
            self.step(1536,we=1,en=1,d=self.f.x[0][0])
            self.step(0,en=1)
            self.rd(1)
        else:
            for a in (1027,0,1023,512,1535,31,32):self.step(a,en=1)
        self.step(1536)
        self.rd(0)
        if self.f.stream:self.rd(0)
        for j in range(1,512):self.rd(j)
        self.rd(0)
        self.begin('held_start',[0,0])
        self.load(0)
        for t in range(1,c+1):self.step(s=int(t in (1,c)))
        for t in range(1,c+1):
            if t==1:self.step(s=1)
            elif t==c:self.rd(0)
            else:self.step()
        self.rd(0)
        if self.f.stream:
            # host locked, but logical core accepts start; no additional external write
            self.plan[-1]['ids'].append(0)
            for t in range(1,c+1):self.wr(147,1,s=int(t==1))
            self.wr(147,1)
        else:
            for j in range(1,512):self.rd(j)
        self.begin('reset_on_last',[0,147,2])
        self.one(0);self.load(147)
        for t in range(1,c):self.step(s=int(t==1))
        self.rd(0,rst=0,s=1)
        self.rd(0);self.rd(511)
        self.one(2)
        if self.f.stream:
            self.budget('one_skip_ok',1,[1])
            self.budget('earliest17',17,range(1,18))
            self.budget('strict17',17,range(1,18),strict=True)
            self.budget('spread17',17,[1+i*(c-2)//16 for i in range(17)],probes=True)
            self.budget('slack17',17,[],probes=True)
            self.budget('one_tail_start',c-2,range(2,c))
            self.budget('one_tail_last',c-2,range(1,c-1))
            self.budget('drain_first',c-1,range(1,c))
            self.budget('drain_strict',c-1,range(1,c),strict=True)
            self.budget('miss_start',0,[1])
            self.budget('miss_last',0,[c-1],strict=True)
            self.budget('miss18',17,range(1,19))
            self.budget('miss64',0,range(1,65))
            self.budget('miss_all',0,range(1,c))
            self.budget('miss_one_tail',c-2,range(1,c))
        self.plan[-1]['end']=len(self.req)
        self.step();self.step()
    def save(self,out):
        put(out/'plan.json',self.plan)
        with (out/'requests.txt').open('w') as g:
            print(len(self.req),file=g)
            for r,s,e,w,a,d in self.req:print(r,s,e,w,f'{a:03x}',f'{d:04x}',file=g)

def execute(out,f,T):
    T.save(out)
    cmds=[['iverilog','-g2012','-DRTL','-DEXP=1']+(['-DSTREAM_VIEW'] if f.stream else [])+
        ['-s','observe','-o','sim']+list(map(str,f.sources))+[str(HERE/'capture.sv')],['vvp','-N','sim']]
    logs=[]
    for i,cmd in enumerate(cmds):
        log=out/('simulate.log' if i else 'compile.log')
        with log.open('xb') as fd:
            ret=subprocess.run(cmd,cwd=out,stdout=fd,stderr=subprocess.STDOUT,timeout=(240 if i else 60),
                               env={**os.environ,'TMPDIR':str(out)})
        logs.append(dict(argv=cmd,exit=ret.returncode,rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss))
        put(out/'commands.json',logs)
        assert ret.returncode==0,(log,ret.returncode)
        text=log.read_text()
        if not i:assert not text,log
        else:
            assert text.count('OBSERVED')==1 and f'OBSERVED ticks={len(T.req)}' in text
            assert not re.search('error|fatal|fail|stop|warning|timeout',text,re.I)
    (out/'sim').unlink()
