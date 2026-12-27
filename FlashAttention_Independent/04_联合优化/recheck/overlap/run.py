"""Generate reproducible single-lane edge stimuli and verify host captures."""
import argparse, collections, csv, gzip, hashlib, io, json, os, random, shutil, struct, subprocess, sys
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent
P=ROOT.parents[1]
sys.path.insert(0,str(P/'control'))
import bench
PERIOD={'B8':14,'guard6':12,'fast':14,'guard':12}
CYCLES={'B8':350,'guard6':323,'fast':304,'guard':307}
SEED=20261226
PACK=struct.Struct('>8H').pack
def sha(b): return hashlib.sha256(b).hexdigest()
def writejson(path,obj):path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')
def vectors(key):
    # Only the same 1200 public, 32 stress, and unequal-scores example as the control bench.
    # Add self-created deterministic directed inputs with constant V or repeated Q/K.
    mode='base2' if key=='B8' else 'wide_eq'
    x,y=bench.data(mode)
    assert x.shape==(1233,3,16,32)
    rng=np.random.default_rng(SEED)
    t=rng.integers(0,65536,(16,3,16,32),dtype=np.int64)
    t[0]=0; t[1]=65535
    t[2:6,2]=t[2:6,2,:1]
    t[6:10,0]=t[6:10,0,:1]
    t[10:12,1]=t[10:12,1,:1]
    t[12:14,:,:,:16]=0; t[14:,:,:,-16:]=0
    spec=bench.mod('wide_spec',P/'numeric/model.py')
    if mode=='base2':u=bench.ref.integer(t)
    else:
        res=spec.evaluate(t,'wide',11)
        tie=np.ptp(res['score'],axis=-1,keepdims=True)==0
        u=np.where(tie,spec.even(t[:,2].sum(axis=1,keepdims=True),16),res['out'])
    assert np.array_equal(u[0],np.zeros((16,32))) and np.all(u[1]==65535)
    assert np.array_equal(u[2:6],t[2:6,2])
    a=np.concatenate((np.concatenate((x,t)).reshape(-1,1536),np.concatenate((y,u)).reshape(-1,512)),axis=1)
    base='extra' if key=='guard' else 'lock'
    assert a[[0,147,2,1204,1232]].astype('>u2').tobytes()==(ROOT/base/key/'stream.bin').read_bytes()
    return a.astype('>u2')

def retire_schedule(key):
    # One packet can retire per cycle after the 192 reads, strictly in order.
    first={'guard6':197,'B8':210,'fast':178,'guard':181}[key]
    low=[4*row+j for j in range(4) for row in range(8)]
    high=low if key=='B8' else [16*g+4*r+2*j+h for g in range(2) for j in range(2) for r in range(4) for h in range(2)]
    order=low+[32+i for i in high]
    out=[]; last=193
    for i in range(64):
        last=max(first+2*order.index(i),last+1)
        out.append(last)
    assert out[-1]==CYCLES[key]
    if key!='B8':
        path=(P/'results' if key=='guard6' else P/'recheck/split')/key/'smoke/pass.json'
        assert out==json.loads(path.read_text())['writes']
    return out

class Host:
    def __init__(self,d,key,data):
        self.d=d; self.key=key; self.rows=data.tolist()
        self.C=CYCLES[key]; self.writes=retire_schedule(key); self.packet={t:i+1 for i,t in enumerate(self.writes)}
        self.buf=open(d/'script.bin','xb',buffering=1024*1024)
        self.out=bytearray();self.t=self.prebusy=self.predone=self.fault=self.ep=self.conflicts=0
        self.accepted=[];self.records=[];self.events=[];self.alias=[];self.count=collections.Counter()
        self.rng=random.Random(SEED)
        self.trace=False; self.starts=[];self.tail=[];self.label='idle'; self.current=0
    def edge(self,addr=None,we=0,wd=0,value=None,start=0,c=0,rst=1,miss=0):
        # A value is passed only when a successful host read/write is expected.
        # There is no lookup of RTL authorization state or DUT response here.
        enable=addr is not None
        if not enable:addr=0
        take=value is not None
        if take: assert enable and rst and not self.fault and not miss
        pkt=self.packet.get(c,0)
        postbusy=int(0<c<self.C)
        postdone=int(c==self.C)
        self.t+=1
        if miss:
            assert pkt and not self.fault
            self.conflicts+=1
            self.events.append(dict(label=self.label,tick=self.t,cycle=c,packet=pkt-1,old_addr=addr,active_request=enable))
        self.fault=(self.fault or miss) if rst else 0
        trace=self.trace and (c>0 or miss or self.fault or not rst)
        flags=(rst|start<<1|enable<<2|we<<3|take<<4|self.prebusy<<5|self.predone<<6|postbusy<<7|postdone<<8|self.fault<<9|miss<<10|trace<<11)
        val=value if take and not we else 0
        self.buf.write(PACK(flags,addr,wd,val,self.current,c,pkt,self.ep))
        self.count['rd8']+=2<=c<=193
        self.count['wr8']+=bool(pkt)
        self.count['busy_start']+=bool(start and self.prebusy and rst)
        self.count['blocked_write']+=bool(enable and we and not take)
        self.count['blocked_read']+=bool(enable and not we and not take)
        self.count['writes']+=bool(take and we)
        if take and not we:
            self.out+=val.to_bytes(2,'big')
            self.count['reads']+=1
            self.count['host_with_core_read']+=2<=c<=193
            self.count['host_with_core_write']+=bool(pkt)
            self.count['completion_read']+=postdone
            self.count['start_read']+=c==1
            if pkt:
                assert (addr-1536)//8!=pkt-1
                if self.trace:self.alias.append([self.t,c,addr-1536,8*(pkt-1)])
        self.count['done']+=postdone
        self.count['reset_edges']+=not rst
        self.count['fault_blocked']+=bool(self.fault and enable and not miss)
        self.prebusy=postbusy; self.predone=postdone
    def reset(self,width=1):
        for i in range(width):
            self.edge(addr=31 if i%2==0 else 1536,we=1-i%2,wd=0xC0DE,start=1,rst=0)
        # Stale prior data must never be re-exposed after reset.
        self.edge(addr=1536)
    def load(self,j,randomize=False):
        self.current=j
        seq=list(range(1536))
        if randomize:self.rng.shuffle(seq)
        for a in seq:
            if randomize and self.rng.randrange(29)==0:
                self.edge(addr=1800,we=1,wd=0xDEAD)  # O writes disabled
            self.edge(a,1,self.rows[j][a],0)
    def read(self,j,n,c=0,start=0):
        self.edge(1536+n,value=self.rows[j][1536+n],start=start,c=c)
        if n==511:self.tail.append(self.t)
    def stream(self,ids,mode,margin=0,strict=0,jitter=False):
        self.ep+=1;self.label=mode
        if self.t:self.reset()
        C=self.C; prefix=513-C+margin
        assert 0<=margin<=C-1
        begin=self.t
        past=None;times=[];back=[];old=None
        for i,j in enumerate(ids):
            self.trace=i<2
            before=self.t+1
            self.load(j,jitter)
            slots=(set(self.rng.sample(range(1,C),margin)) if jitter else set(range(1,margin+1)))
            cur=prefix
            if jitter:
                for _ in range(self.rng.randrange(0,7)):self.edge(addr=509)
            launch=self.t+1
            if i and not jitter:assert launch-past==2048+strict+margin
            times.append(launch);past=launch
            for c in range(1,C+1):
                st=int(c in (1,2,193,194,C-1,C) or (jitter and self.rng.randrange(5)==0))
                if c==C and not strict:self.read(j,0,c,st)
                elif i and c<C and c not in slots:
                    self.read(old,cur,c,st);cur+=1
                else:
                    # A rejected request never consumes host bandwidth or alters QKV.
                    if c%3==0:self.edge(addr=95,we=1,wd=0xDEAD,start=st,c=c)
                    else:self.edge(addr=512,start=st,c=c)
            if i:assert cur==512
            stop=512 if i==len(ids)-1 else prefix
            for n in range(1-strict,stop):
                if jitter and self.rng.randrange(16)==0:
                    self.edge(addr=1536+(n+1)%512)
                self.read(j,n)
            old=j
            back.append([j,before,launch,launch+C-1,self.t])
        total=self.t-begin
        if not jitter:assert total==len(ids)*(2048+strict)+C-1+(len(ids)-1)*margin
        tails=self.tail[-len(ids):]
        for row,tail in zip(back,tails,strict=True):row.append(tail)
        self.records.append(dict(mode=mode,frames=len(ids),margin=margin,strict=strict,ticks=total,
            ii_min=min(np.diff(times).tolist()),ii_max=max(np.diff(times).tolist()),edges=back))
    def fault_case(self,skip):
        self.ep+=1;self.trace=True;self.label=f'deadline_{skip}'
        self.reset(2);C=self.C
        # Equal, but different, constant 0000 and ffff frame data expose any stale substitution.
        self.load(1233)
        for c in range(1,C):self.edge(c=c,start=int(c==1))
        self.read(1233,0,C)
        prefix=513-C
        for n in range(1,prefix):self.read(1233,n)
        self.load(1234)
        head=prefix
        for c in range(1,C+1):
            st=int(c==1 or c==C)
            block=(c<=skip)
            miss=int(not self.fault and self.packet.get(c,0)==1+head//8)
            if miss or self.fault or block:
                self.edge(None if block else 1536+head,start=st,c=c,miss=miss)
            else:self.read(1233,head,c,st);head+=1
        assert self.fault and head<512
        for r in range(32):
            self.edge(1536 if r%2 else 0,we=int(r%2==0),wd=0x1234)
        self.events[-1].update(first_unread=head,old_value=self.rows[1233][1536+head],new_value=self.rows[1234][1536+head],reject_probes=32)
        # Recovery always reloads through the host. No backdoor initialization.
        self.reset(3)
        self.solo(1234)
    def solo(self,j):
        self.load(j)
        for c in range(1,self.C+1):
            # Includes a simultaneous rejected write on start, and busy restarts.
            self.edge(42,we=1,wd=0xbeef,c=c,start=int(c in (1,2,3,self.C)))
        for n in range(512):self.read(j,n)
    def interrupt(self,cut):
        self.ep+=1;self.trace=True;self.label=f'interrupt_{cut}'
        self.reset()
        if cut==0:
            # Abort a partial QKV load, then overwrite all inputs.
            for a in range(1153):self.edge(a,1,0x4a4a,0)
        else:
            self.load(1234)
            for c in range(1,self.C+1):self.edge(start=int(c==1),c=c)
            p=513-self.C
            for n in range(p):self.read(1234,n)
            self.load(1233)
            for c in range(1,cut+1):
                self.read(1234,p+c-1,c,start=int(c in (1,2,cut)))
        self.count['interrupts']+=1
        self.reset(1+cut%3)
        self.solo(1235+cut%12)
    def finish(self):
        self.buf.close()
        writejson(self.d/'trace_plan.json',dict(seed=SEED,core=self.key,period=PERIOD[self.key],write_edges=self.writes,
            streams=self.records,conflicts=self.events,concurrent_writes=self.alias))
        return dict(key=self.key,ns=PERIOD[self.key],cycles=self.C,ticks=self.t,conflicts=self.conflicts,
            counts=dict(self.count),script_sha256=sha((self.d/'script.bin').read_bytes()),expected_host_sha256=sha(self.out))
def verify(d,tool,h,meta):
    cmd=['vvp','-N','../audit.vvp'] if tool=='iv' else ['../obj/Vaudit']
    with (d/f'{tool}.log').open('x') as log:
        subprocess.run(['/usr/bin/time','-v','-o',f'{tool}.usage',*cmd],cwd=d,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
    fields=['ticks','writes','reads','rd8','wr8','host_with_core_read','host_with_core_write']
    line='PASS '+' '.join(f"{k}={meta['ticks'] if k=='ticks' else meta['counts'][k]}" for k in fields)
    assert (d/f'{tool}.log').read_text().splitlines().count(line)==1
    actual=bytes.fromhex((d/'host.hex').read_text())
    assert actual==h.out
    (d/f'{tool}.u16be').write_bytes(actual)
    (d/'host.hex').unlink()
    ev=(d/'events.log').read_bytes()
    (d/f'{tool}.log.gz').write_bytes(gzip.compress(ev,compresslevel=4,mtime=0))
    (d/'events.log').unlink()
    print(h.key,d.name,tool,line,flush=True)
    return dict(host_sha256=sha(actual),events_sha256=sha(ev))
def main():
    assert __debug__
    ap=argparse.ArgumentParser()
    ap.add_argument('folder');ap.add_argument('key',choices=PERIOD)
    ap.add_argument('kind',choices=['quick','at_risk','full','reserve'])
    a=ap.parse_args();key=a.key;kind=a.kind
    d=ROOT/a.folder/key/kind;d.mkdir()
    mat=vectors(key)
    (d/'vectors.bin').write_bytes(mat.tobytes())
    h=Host(d,key,mat)
    if kind=='quick':h.stream([0,147,2,1204,1232],'smoke')
    elif kind=='at_risk':
        h.stream([1233,1234,1235,1236,1237],'arbitrary_idle',h.C-1,1,True)
        h.stream([0,2,147,1204,1232],'fully_drained',h.C-1,1,False)
        h.stream([1237,1238,1240,1241,1242],'reserved17',17,0,False)
        for skip in (1,64,512):h.fault_case(skip)
        cuts=sorted({0,1,2,32,128,192,193,194,h.writes[0]-1,h.writes[0],h.writes[32],h.writes[-2]})
        for cut in cuts:h.interrupt(cut)
    elif kind=='full':h.stream(range(1249),'continuous')
    else:
        for margin in [0,1,3,8,19,64,130,h.C-2,h.C-1]:
            ids=h.rng.sample(range(1249),10)
            h.stream(ids,'bounded_'+str(margin),margin,0,True)
        for cut in sorted(set(h.writes[:-1]+[1,2,31,64,192,193])):
            h.interrupt(cut)
    meta=h.finish()
    meta.update(kind=kind,vector_sha256=sha(mat.tobytes()),generator=sha(Path(__file__).read_bytes()))
    tools=['vl','iv'] if kind in ('quick','at_risk') else ['vl']
    for tool in tools:meta[tool]=verify(d,tool,h,meta)
    if len(tools)==2:
        # Inactive addresses / data are don't-cares, and may be X in four-state simulation.
        def normalized(tool):
            for line in gzip.decompress((d/f'{tool}.log.gz').read_bytes()).splitlines():
                f=line.split()
                yield f if f[9]==b'ff' else f[:10]
        assert all(a==b for a,b in zip(normalized('iv'),normalized('vl'),strict=True))
    if kind=='full':
        assert h.out==mat[:,1536:].tobytes()
        assert h.count['done']==1249 and h.count['writes']==1249*1536
        assert h.count['rd8']==1249*192 and h.count['wr8']==1249*64
    writejson(d/'summary.json',meta)
    for name in ('script.bin','vectors.bin'):(d/name).unlink()
if __name__=='__main__':main()
