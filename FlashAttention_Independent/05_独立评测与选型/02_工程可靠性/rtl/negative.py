"""Development-only falsification. Work on parameter overrides, compile-time pin faults, or local copies."""
from cold import *
from bus import prepare_bus,assess
import shutil

def wrong(d,name,row,data,i,explicit,mut=None):
    d.mkdir()
    mutated=None
    if mut:
        p=ROOT/row['design']/'rtl/div.sv'
        old,new=mut
        check(p.read_text().count(old)==1,old)
        changed=d/'div.sv'
        changed.write_text(p.read_text().replace(old,new))
        mutated=[changed if f==p else f for f in sources(row)]
    prepare(d,row,explicit,mutated)
    qkv,y,rc,msg,raw=launch(d,i,data,row['model'],orig=i==0)
    (d/'sim.log').write_text(msg)
    got=unpack(raw)
    diff=sum(a!=b for a,b in zip(re.findall('....',y.hex()),re.findall('....',got.hex()),strict=True))
    check(rc and diff and 'PASS' not in msg and f'FAIL: {diff} of 512 output words differ from golden' in msg,(name,msg[:320]))
    if i==1233:check(y==b'\0\x80'*512 and got==b'\0\x55'*512,(name,got[:8]))
    if name=='tiny':check(diff==281,'tiny default')
    (d/'cold.vvp').unlink()
    return dict(name=name,id=i,exit=rc,wrong_words=diff,first=msg.splitlines()[0],stimulus=sha(qkv),model=sha(y),actual=sha(got),
                binding=explicit,mutated_sha=file_sha(changed) if mut else None)

def main():
    from data import src,expected
    check_teacher()
    rows=load()
    data=src(HERE/'dev_input',False)
    check(all(data[k]==v for k,v in expected(data['qkv'])),'goldens')
    dst=Path(sys.argv[1]).resolve();dst.mkdir()
    events={}
    for name,row in rows.items():
        explicit=0 if row['default_exp_mode'] else None
        i=1233 if row['model']=='wide_eq' else 0
        events[name+'_mode0']=wrong(dst/(name+'_mode0'),name,row,data,i,explicit)
        print(name,events[name+'_mode0']['first'],flush=True)
    for target,i,before,after in [('lag',0,"PIPE_END=16'haaaa","PIPE_END=16'ha492"),
          ('tie',1238,"wire full_tie=(den[16]==21'd1048560)","wire full_tie=1'b0 && (den[16]==21'd1048560)")]:
        events[target]=wrong(dst/target,'guard309',rows['guard309'],data,i,None,(before,after))
    d=dst/'pin';d.mkdir()
    entries=[(0,0,0,512,1024,1536,0,0),(1,1236,0,512,1024,1536,303,0),(2,1,512,1024,0,1536,0,0)]
    row=rows['fast304']
    prepare_bus(d,'fast304',row,data,entries,True)
    for j,desc in enumerate(['ok','address ','direction/en ','X/Z transfer','state ','snapshot ','X/Z transfer','payload ']):
        r=sp.run([V,'-N','bus.vvp',f'+FAULT={j}'],cwd=d,capture_output=True,text=True,timeout=30)
        msg=r.stdout+r.stderr
        (d/f'fault_{j}.log').write_text(msg)
        if j:
            check(r.returncode and desc in msg and 'FATAL' in msg and 'PASS' not in msg,(j,msg[:400]))
            events[f'fault_{j}']=dict(exit=r.returncode,first=next(s for s in msg.splitlines() if 'FATAL' in s))
            continue
        (d/'bus.log').write_text(msg)
        events['pin_positive']=assess(d,'fast304',row,data,entries,r.returncode,'smoke')
        for file,tag,edit in [('bus.log','ID',lambda s:s.replace(b'FRAME 0 0 ',b'FRAME 0 520 ',1)),
                 ('snapshot.hex','word',lambda s:s[4:]),
                 ('beats.log','transfer',lambda s:s[s.index(b'\n')+1:]),
                 ('bus.log','warning',lambda s:s+b'WARNING: post-PASS diagnostic\n'),
                 ('bus.log','duplicate',lambda s:s+b'PASS complete=2 interrupted=1\n')]:
            orig=(d/file).read_bytes()
            altered=edit(orig)
            check(altered!=orig,'negative edit')
            (d/file).write_bytes(altered)
            try: assess(d,'fast304',row,data,entries,r.returncode,'smoke')
            except ValueError as e:events['reject_'+tag]=str(e)[:240]
            else:raise ValueError('uncaught '+tag)
            (d/file).write_bytes(orig)
    for f in ['bus.vvp','qkv.u16be','expected.u16be']:(d/f).unlink()
    dump(dst/'negative.json',events)
    print('PASS',len(events)-1,'negative and one positive')
if __name__=='__main__':main()
