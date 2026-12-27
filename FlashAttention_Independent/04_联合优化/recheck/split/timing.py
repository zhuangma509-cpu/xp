"""Direct Icarus measurement on teacher ID 0 for each new and previous core."""
from run import R,bench
from verify import save
import numpy as np
def intervals(t):
    seq=[]
    for c in t:
        if not seq or seq[-1][-1]+1!=c:seq.append([c])
        else:seq[-1].append(c)
    return ' '.join(f'{s[0]}-{s[-1]}' if len(s)>1 else str(s[0]) for s in seq)
def trace(name):
    old=name in ['rapid','guard6','exact320']
    d=((R.parents[1]/'results' if old else R)/name)/'design'
    sd=R/'timing'/name
    b=sd/'build';b.mkdir(parents=True)
    src=bench.B/'tb'
    files=[d/s for s in bench.SOURCES]+[src/'simple_sram_8port.v',src/'tb_flash_attention.v',bench.R/'common/tools/course_watch.sv',R/'timing.sv']
    cmd=['iverilog','-g2012','-DFA_EXP_MODE=1',*([] if old else ['-DSPLIT']),'-s','tb_flash_attention','-s','course_watch','-s','timing','-o','trace.vvp',*files]
    bench.run(sd,cmd,sd/'compile.log')
    x,y=bench.data('base2' if name.startswith('exact') else 'wide_eq')
    for n,v in zip(['q','k','v','expected'],[*x[0],y[0]],strict=True):bench.mem(b/(n+'.mem'),v)
    log=bench.run(sd,['vvp','-N','trace.vvp'],sd/'sim.log')
    assert 'PE total=16384' in log and log.count('PASS: all 512 output words match golden')==1
    (sd/'trace.vvp').unlink()
    t=np.genfromtxt(sd/'trace.csv',delimiter=',',names=True,dtype=int)
    assert list(t['c'])==list(range(1,len(t)+1)) and not (t['read']*t['retire']).any()
    assert (t['read'].sum(),t['retire'].sum(),t['offer'].sum(),t['qk'].sum(),t['pv'].sum(),t['mac'].sum())==(192,64,64,128,128,16384)
    assert (t['vports'].sum(),t['raw_qk'].sum(),t['raw_pv'].sum(),t['cap'].sum(),t['consume'].sum())==(192,32 if old else 64,128,32,32)
    assert np.array_equal(t['sm'][t['sm']>=0],np.arange(32))
    def hits(k):return t['c'][t[k]>0]
    def peak(x):
        a=np.cumsum(x)
        assert a.min()>=0 and a[-1]==0
        return a.max()
    part=0 if old else peak(np.where(t['c']<100,t['raw_qk'],-t['raw_qk']))
    score=peak(t['cap']-t['consume'])
    rob=peak(t['offer']-t['retire'])
    qs=128-t['qf'].sum();ks=128-t['kf'].sum()
    return dict(name=name,cycles=len(t),qk=intervals(hits('qk')),pv=intervals(hits('pv')),
      mac=t['mac'].sum(),util=256/len(t),q_read_vec=qs,k_read_vec=ks,v_read_vec=t['vports'].sum(),v_ports=t['vports'].max(),
      raw_qk=intervals(hits('raw_qk')),raw_pv=intervals(hits('raw_pv')),cap=intervals(hits('cap')),
      partial_peak=part,score_peak=score,fetch=intervals(hits('fetch')),alphas=t['alpha'].sum(),weights=t['fetch'].sum()-t['alpha'].sum(),
      sm_last=' '.join(str(t['c'][t['sm']==7+8*b][0]) for b in range(4)),
      first_offer=hits('offer')[0],first_write=hits('retire')[0],last_write=hits('retire')[-1],read_overlap=(t['read']*t['offer']).sum(),
      bypass=t['bypass'].sum(),stored=t['store'].sum(),peak=rob,pv0_peak=t['focc'].max(),pv1_peak=t['socc'].max())
if __name__=='__main__':
    rows=[]
    for n in ['rapid','fast','guard6','guard','exact320','exact']:
        r=trace(n)
        print(n,r['cycles'],r['mac'],r['sm_last'],r['score_peak'],flush=True);rows.append(r)
    save('timing.csv',rows)
