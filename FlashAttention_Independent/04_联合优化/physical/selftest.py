"""Cross-check the gate checker on authentic passes and failures, plus synthetic faults."""
from pathlib import Path
import argparse,csv,re,shutil,subprocess,sys,tempfile,json
from xrun import HIST,HERE,BASE
from gate import validate
RESEARCH=HIST/'research'
def history(corner):
    src=HIST/'timing'
    return src/(src/f'350_{corner}.selected').read_text().strip()
def verdict(root,src,name,expect):
    try:
        r=validate(root,src,(src/'simulate.log').read_text(),'archive')
    except (ValueError,AssertionError) as err:
        if expect: raise
        print('REJECT',name,str(err)[:230],flush=True)
    else:
        if not expect: raise RuntimeError(f'accepted corrupted trial {name}')
        print('ACCEPT',name,r,flush=True)
def mutate(src,file,before,after):
    data=(src/file).read_text()
    if before not in data: raise ValueError(before)
    (src/file).write_text(data.replace(before,after,1))
def correlate(out):
    def read(path,kind):
        for line in path.read_text().splitlines():
            tok=line.split()
            if tok and tok[0] in kind:
                yield tok[0],int(tok[1]),tok[2],tok[3]
    fast=list(read(RESEARCH/'first_read/full1/control.txt',{'V','A','B'}))
    slow=list(read(RESEARCH/'pulse/plain_slow/counter_events.txt',{'V'}))
    freshfast=list(read(HERE/'pulse/fast_extra/simulate.log',{'V'}))
    freshslow=list(read(HERE/'pulse/slow_extra/simulate.log',{'PIN'}))
    first=[('V',100,'core/queued_reg/Q','0'),('V',112,'core/pipe_valid_reg/Q','0'),
           ('V',299,'core/wr_INST_0_i_3/I0','0'),('V',326,'core/wr_INST_0_i_3/I1','0')]
    assert all(q in fast and q in freshfast for q in first)
    first+=[('A',545000,'core/wr_INST_0_i_3/O','x'),('V',553112,'core/busy_reg/Q','1'),
            ('V',553489,'core/wr_INST_0/O','x'),('V',554221,'core/en[7]_INST_0_i_1/O','x'),
            ('V',554322,'wr','x')]
    first+=[('V',554628,'en'+str(i),'x') for i in range(8)]
    first+=[('B',565000,'core/wr_INST_0_i_3/O','x')]
    assert all(q in fast for q in first)
    assert not any(t[0]=='V' and t[2]=='core/wr_INST_0_i_3/O' and t[3]=='0' for t in fast)
    oldpins={'Q5':'core/reads_reg[5]/Q','L5I5':'core/reads[5]_i_1/I5',
             'L5I3':'core/reads[5]_i_1/I3','L5O':'core/reads[5]_i_1/O','F5D':'core/reads_reg[5]/D'}
    old=[(t,oldpins[n],x) for _,t,n,x in slow if n in oldpins and 1001000<=t<=1015340]
    assert old==[(t,n,x) for _,t,n,x in freshslow if n in oldpins.values() and 1001000<=t<=1015340]
    assert next(q for q in old if q[2]=='x')==(1001903,'core/reads[5]_i_1/O','x')
    assert old[-1]==(1015340,'core/reads_reg[5]/Q','x')
    line=next(l for l in (RESEARCH/'pulse/plain_slow/counter_events.txt').read_text().splitlines() if l.startswith('B 1027000 '))
    _,ts,count,wr,en,adr,rd=line.split()
    assert count=='00x00001' and en=='ff' and wr=='0' and rd=='x'*128
    assert len(adr)==88
    for j in range(8):
        want=f'{513+32*j:011b}'
        got=adr[77-11*j:88-11*j]
        assert got==want[0]+'x'+want[2:]
    with (out/'events.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['corner','kind','time_ps','pin','value','local_match'])
        for k,t,n,x in first: w.writerow(['fast',k,t,n,x,'YES' if (k,t,n,x) in freshfast else 'NA'])
        for t,n,x in old: w.writerow(['slow','V',t,n,x,'YES'])
        w.writerow(['slow','B',ts,'sram_addr[87:0]',adr,'NA'])
    print('LINKED fast events=4 slow events=',len(old),'slow address bit9 only x in all lanes',flush=True)
def main():
    out=Path(sys.argv[1]).resolve()
    cmd=[sys.executable,'-B',str(HERE/'gate.py'),'--src',str(BASE),'--out',str(out),'--frozen']
    subprocess.run(cmd,check=True)
    for side in ['slow','fast']:
        verdict(out,history(side),side,True)
    for label in ['pulse/plain_slow','pulse/probe1','pulse/plain_fast','first_read/full1']:
        verdict(out,RESEARCH/label,label,False)
    tests=[('missing_done','simulate.log','FINISHED','HELD'),
           ('false_success','simulate.log','FINISHED','Fatal: bad gate\nFINISHED'),
           ('tchk','simulate.log','FINISHED','Timing violation\nFINISHED'),
           ('boundary','simulate.log','FINISHED','BOUNDARY_CHANGE\nFINISHED'),
           ('missing_enable','samples.txt',' ff ',' xx '),
           ('read_corruption','bus.txt','0 0 2 0 ff 1c03','0 0 2 0 ff 1c01'),
           ('unknown_addr','samples.txt',' ff 1c03',' ff 1c0x'),
           ('readback','output.mem',(history('slow')/'output.mem').read_text()[:4],'ffff')]
    for name,file,before,after in tests:
        with tempfile.TemporaryDirectory(dir=out) as work:
            trial=Path(work)
            for f in ['samples.txt','simulate.log','output.mem','bus.txt']: shutil.copyfile(history('slow')/f,trial/f)
            mutate(trial,file,before,after)
            verdict(out,trial,name,False)
    correlate(out)
if __name__=='__main__': main()
