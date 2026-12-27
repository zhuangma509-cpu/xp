"""Read-only independent checks for the preserved endpoint and counterfactual logs. No simulator imports."""
from observe import *
from trajectory import trajectory
assert __debug__
root=P/'run1';f=root/MODE
n=0;unmounted=0
for sub in ['run1','native1','grid1']:
    for manifest in (P/sub).rglob('inputs.sha256'):
        for line in manifest.read_text().splitlines():
            expected,name=line.split('  ',1)
            src=(manifest.parent/name).resolve()
            if not src.exists() and '/media/' in str(src):
                unmounted+=1;continue
            assert digest(src)==expected,(manifest,src)
            n+=1
print('input hashes verified',n,'unavailable external library files',unmounted)
for name in ['input.mem','plan.txt','sample.svh','samples.txt','bus.txt','output.mem']:
    assert digest(f/name)==digest(HISTORY/MODE/name)
assert json.loads((f/'result.json').read_text())['status']=='FAIL'
assert (f/'bench.sv').read_text().startswith((HISTORY/MODE/'bench.sv').read_text().split('endmodule')[0])
assert (f/'simulate.log').read_text().count('FINISHED completed=4 aborted=1')==1
assert 'Fatal:' not in (f/'simulate.log').read_text()
taps,q,e=load(root)
bad=[];cnt=0
for (i,c),v in q.items():
    if taps[i]['kind']=='CARRY4':
        cnt+=1
        assert v[:4]==v[4:8] and v[-3]==format((int(v[-1],2)*2+(int(v[0])|int(v[1])))%16,'04b')
        if int(v[-2],2)!=(int(v[3],2)^int(v[-3],2)):bad.append((i,c))
assert bad==[('238',255)] and cnt==18603
site=taps['238']['cell'];src=window(q,e,'238',255)
assert [(r[0],r[-2]) for r in src[-2:]]==[(4096105,'0100'),(4096107,'0101')]
assert [r[0] for r in compressed(src,[1,2,3,4])[-3:]]==[4096012,4096013,4096015]
assert q['239',255]==['1','1','1'] and q['240',255]==['1','0','1','1']
def path_events(i,col,bit):
    vals=[(t,state[col-1][-(bit+1)]) for t,*state in window(q,e,i,255)]
    return compressed(vals,[1])
for a,b,c,i,j in [('239',3,0,4,1),('240',4,0,4,0),('193',11,3,1,0),('194',10,3,3,0)]:
    assert path_events(a,b,c)==path_events('238',i,j)
h,cells,tail=sdfblocks(MODELS/'post_time_fast.sdf')
for row in tail.splitlines():
    line=row.replace(chr(92),'')
    if any(site+'/'+p+' ' in line for p in ['S[0]','S[1]','DI[0]','CI']):print('synchronized exposed pins',line.strip())
ref=readpipe(root/'rtl/pipeline.txt');gate=readpipe(f/'pipeline.txt')
summary=[]
stages=trajectory('fast',2,252,259,273,254,ref,gate,summary)
assert len(stages)==16 and stages[9][-1]==1 and sum(x[-1] for x in stages)==1
assert (summary[0]['ideal'],summary[0]['wrong'])==(356,351)
print('first unique CARRY4 discrepancy',cnt,bad,site,'stable_ps',edge(255)-src[-1][0])
# Direct full-word FDRE boundary reconstruction for step[10].
pre=[];post=[];D=Q=0
for k in range(22):
    id=next(i for i,p in taps.items() if p['cell']==f'core/math[2].unit/step[10].sampled.rr_reg[{k}]')
    name=taps[id]['cell']
    setuphold=[tuple(map(float,p)) for p in re.findall(r'\(SETUPHOLD \((?:pos|neg)edge D\) \(posedge C\) \( *([-0-9.]+)[^)]*\) \( *([-0-9.]+)',cells[name])]
    assert len(setuphold)==2
    temporal=compressed(e[id],[4])
    t0=max(t for t,v in temporal if t<edge(255))
    t1=min(t for t,v in temporal if t>edge(255))
    pre.append(edge(255)-t0-max(v[0] for v in setuphold));post.append(t1-edge(255)-max(v[1] for v in setuphold))
    assert q[id,255][1:3]==['1','0']
    D|=int(q[id,255][3])<<k;Q|=int(q[id,256][4])<<k
assert D==Q==0x2096bc
print('22 FDRE, setup/hold margins ps from visible signals',min(pre),min(post),'D and Q',hex(D))
manual=P/'native1'
assert (manual/'111_paired.sdf').read_text()==h+'\n(CELL '+cells[site]+'\n)\n'
sim=(manual/'111_paired/sim.log').read_text().splitlines()
ev=[(int(t),ci,cy,di,s,o,co) for _,t,ci,cy,di,s,o,co in [l.split() for l in sim if l.startswith('EDGE ')]]
assert [t for t in ev if t[0]<4095273][-1][1:]==(*src[0][1:5],*src[0][-2:])
ev=[(src[0][0],*src[0][1:5],*src[0][-2:])]+[r for r in ev if r[0]>=4095273]
for col in range(1,7):
    assert compressed(ev,[col])==compressed(src,[col if col<5 else col+5])
for n in range(1,14):assert f"SUFFIX {n} {'0100' if n<3 else '0101'} 0011" in sim
assert 'SPACED 0100 0011' in sim
print('raw trigger, input/output event identity, 13 suffixes checked')
limits={'vendor_paired_ref':5,'vendor_paired_full':0,'vendor_ug900_ref':5,'vendor_two_ref':0,'plain_paired_ref':5,'plain_paired_full':0,'plain_paired_noSDF':5,'vendor_paired_S110':20,'vendor_paired_C78':17,'vendor_paired_nonlast':5,'vendor_paired_reverse':7}
for name,bound in limits.items():
    text=(P/'grid1'/name/'sim.log').read_text()
    assert 'MICRO_END' in text and 'INIT_BAD' not in text
    points=[l.split() for l in text.splitlines() if l.startswith('DATA ')]
    assert len(points)==len(set((a,b) for _,a,b,o,co in points))==16384
    assert all(1<=int(a)<=128 and 1<=int(b)<=128 and co=='0011' and o==('0101' if int(a)+int(b)<bound else '0100') for _,a,b,o,co in points)
print('all grid points verified',len(limits)*16384,'diagnosis only, qualification FALSE')
