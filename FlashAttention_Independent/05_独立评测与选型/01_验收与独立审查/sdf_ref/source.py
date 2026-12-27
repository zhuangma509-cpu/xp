"""Five-cell challenge using original two LUTs and three CARRY4s on historical guard6 fast MIN."""
from wire import *
raw=read(D)
sdfcells=raw.split('(CELL \n')
src=[refs[x].split()[1].rsplit('/',1)[0] for x in labels]
needed=[site,*src]
blocks=[block for block in sdfcells[1:-1] if re.search(r'\(INSTANCE (.+)\)',block)[1] in needed]
assert len(blocks)==5
header=sdfcells[0]+''.join('(CELL \n'+b for b in blocks)+'(CELL \n'+sdfcells[-1].split('(INTERCONNECT ')[0].rstrip()+'\n'
def escaped(n):return chr(92)+n.split('/')[-1].replace(chr(92),'')+' '
def net(probe,lag=None):
    v,_,_=case('vendor',probe,False)
    v=v.split(chr(96)+'celldefine')[0]+v[v.index('module micro;'):]
    drivers="""wire [3:0] recovered,carry,discard1,discard2;
CARRY4 SRC_DI(.CI(1'b0),.CYINIT(1'b0),.DI(4'b0),.S({rd,3'b0}),.CO(discard1),.O(recovered));
CARRY4 SRC_CI(.CI(1'b0),.CYINIT(1'b0),.DI({rc,3'b0}),.S(4'b0),.CO(carry),.O(discard2));
LUT3 #(.INIT(8'h69)) SRC_S0(.I0(r0),.I1(1'b1),.I2(1'b0),.O(s[0]));
LUT2 #(.INIT(4'h9)) SRC_S1(.I0(r1),.I1(1'b1),.O(s[1]));
"""
    for name,orig in zip(['SRC_DI','SRC_S0','SRC_S1','SRC_CI'],src):drivers=drivers.replace(name,escaped(orig))
    v=v[:v.index('driver1 b0')]+drivers+v[v.index('CARRY4 '+target):]
    v=v.replace('wire ci; wire [3:0] di,s;','wire [3:0] s;').replace('assign di[3:1]=0;','')
    v=v.replace('di[0]','recovered[3]').replace('ci','carry[3]')
    assert '.CI(carry[3])' in v
    if lag is not None:
        # Recreate S0,S1,CI arrivals at the *sources* with offsets 0,1,3ps. No changes during the earlier isolated-edge test.
        base=1000
        expected=[(base+s-lag[k],title) for k,s,title in [(1,0,'r0'),(2,1,'r1'),(3,3,'rc')]]
        scheduler='fork\n'+''.join('begin #%d; %s=1; end\n'%(delay,title) for delay,title in expected)+'join'
        v=v.replace('r0=1; #1;r1=1;#2;rc=1;',scheduler)
    return v
def make(inc,cut=False):
    text=header
    for k in refs: # original ordering
        delta=inc[labels.index(k)]
        row=refs[k]
        if delta:row=re.sub(r'(\d+\.\d+)',lambda m:f'{float(m[1])+delta:.1f}',row)
        text+='      '+row+'\n'
    text+=')\n'
    assert text.count('(')-text.count(')')==3
    return text if cut else text+')))\n'
zero=[0,0,0,0]
plans=[]
for i in range(4):
    z=zero.copy();z[i]=changes[i];plans.append(('one_'+str(i),True,[],z,False))
plans=[('base',True,[],zero,False),*plans,('bitonly',True,[],changes[:3]+[0],False),
       ('nofeedback',False,[],zero,False),('nofeedback_all',False,[],changes,False),
       ('paired',True,['-pulse_e','0'],zero,False),('paired_all',True,['-pulse_e','0'],changes,False),
       ('open',True,[],zero,True),('open_all',True,[],changes,True)]
dump(B/'plan.json',dict(names=needed,arcs=refs,changes=changes,plans=plans,
      hypotheses='Isolated vector DI0 S0 S1 increments have zero visible effect, scalar CI increment moves O. Calibrate input phase once by the four source transitions before attempting three-edge stimulus.'))
print('plan',sha(read(B/'plan.json')))
def go(name,probe,opts,z,cut,lag):
    while int(re.search(r'MemAvailable:\s+(\d+)',read(Path('/proc/meminfo')))[1]) < 8*1024*1024:time.sleep(10)
    v=net(probe,lag)
    s=make(z,cut)
    output=run(name,v,s,[a+b for a,b in zip([370,10,9,0],z)],'vendor',probe,opts)
    print(name,output['src'],output['exposed'],output['last'],output['end'],len(output['warning']))
    if lag is not None and probe:
        observed=read(B/name/'xsim.stdout')
        last=[(int(k),int(t)) for k,t in re.findall(r'^SRC (\d+) (\d+) 1$',observed,re.M) if int(t)>155000]
        assert last==[(1,156000),(2,156001),(3,156003)],last
    return output
cal=go('calibrate',True,[],zero,False,None)
entries=[]
for x in plans:
    output=go(*x,cal['src'])
    if entries:output['shift_ps']=[u-v for u,v in zip(output['last'],entries[0]['last'])]
    entries.append(output)
    dump(B/'summary.json',entries)
