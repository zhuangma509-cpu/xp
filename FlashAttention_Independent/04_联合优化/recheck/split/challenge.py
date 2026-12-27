"""Isolated diagnostic mutants and direct, default-mode teacher cold starts.
No edits to the tested designs. A mutant must fail at its intended detector.
"""
from run import R,bench
from reset import directed
import numpy as np, subprocess,shutil,hashlib,json,gzip,concurrent.futures as cf
def negative():
    d=R/'fast/design';sweep=d.parent/'sweep'
    target=R/'mutants'
    target.mkdir()
    shutil.copyfile(sweep/'oracle.mem',target/'oracle.mem')
    # new line text only, compiled in place of the original file
    tests=[
      ('miss_d16','wave.sv',"tag[4]?5'd7:5'd15","tag[4]?5'd7:5'd31",'raw timing c=43'),
      ('lost_bit','direct4.sv','packed_half[j*36+:36]=result[j*37+:36]',"packed_half[j*36+:36]={1'b0,result[j*37+:35]}",'QK score id=20 c=108'),
      ('late_p1','direct4.sv','pv ? pvalid[{group_id,key_id}]','pv ? (pvalid[{group_id,key_id}] && (job!=9 || reads>=154))','issue window id=20 c=155'),
      ('lost_offer','course381.sv','offer && !read_req && incoming==head','offer && incoming==head','offer blocked read c=178')]
    x,labels=directed()
    assert labels[20]=='all_ones'
    y=np.fromfile(sweep/'expected.u16be','>u2').reshape(-1,16,32)
    rows=[]
    for name,src,old,new,detect in tests:
        sd=target/name;sd.mkdir()
        s=(d/'rtl'/src).read_text()
        assert s.count(old)==1
        (sd/src).write_text(s.replace(old,new))
        files=[(sd/src if f=='rtl/'+src else d/f) for f in bench.SOURCES]+[bench.B/'tb/simple_sram_8port.v']
        (sd/'plan.txt').write_text('20 0 512 1024 1536 0 0 7\n')
        bench.mem(sd/'qkv.mem',x[20]);bench.mem(sd/'expected.mem',y[20])
        bench.run(sd,['iverilog','-g2012','-s','bench','-s','probe','-o','check.vvp',*files,sweep/'bench.sv',sweep/'probe.sv'],sd/'compile.log')
        cmd=['vvp','-N','check.vvp','+PLAN=plan.txt','+QKV=qkv.mem','+EXPECT=expected.mem','+TOTAL=1']
        r=subprocess.run(cmd,cwd=sd,capture_output=True,text=True,timeout=30)
        z=r.stdout+r.stderr
        (sd/'sim.log').write_text(' '.join(cmd)+'\n'+z)
        print(name,r.returncode,z[:340],flush=True)
        assert r.returncode and detect in z and 'END ' not in z
        rows.append(dict(case=name,detector=detect,exitcode=r.returncode))
        (sd/'check.vvp').unlink()
    (target/'pass.json').write_text(json.dumps(rows,indent=2)+'\n')
def bare(name):
    d=R/name/'design'
    x,labels=directed()
    sd=d.parent/'bare'
    sd.mkdir()
    y=np.fromfile(d.parent/'sweep/expected.u16be','>u2').reshape(-1,16,32)
    cfg=json.loads((d.parent/'config.json').read_text())
    files=[d/f for f in bench.SOURCES]+[bench.B/'tb/simple_sram_8port.v',bench.B/'tb/tb_flash_attention.v']
    cmd=['iverilog','-g2012','-s','tb_flash_attention','-o','bare.vvp',*files]
    bench.run(sd,cmd,sd/'compile.log')
    def one(i):
        work=sd/f'case{i:03}'
        b=work/'build';b.mkdir(parents=True)
        for n,v in zip(['q','k','v','expected'],[*x[i],y[i]],strict=True):bench.mem(b/(n+'.mem'),v)
        log=bench.run(work,['vvp','-N',sd/'bare.vvp'],work/'sim.log')
        assert log.count(f"PASS: all 512 output words match golden ({cfg['cycles']} compute cycles)")==1
        data=bytes.fromhex((b/'rtl_output.mem').read_text())
        assert data==y[i].astype('>u2').tobytes()
        shutil.rmtree(work)
        return data,f'CASE {i} {labels[i]}\n'+log
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        runs=list(pool.map(one,range(len(x))))
    raw=b''.join(q for q,z in runs)
    (sd/'actual.u16be').write_bytes(raw)
    (sd/'cold.log.gz').write_bytes(gzip.compress(''.join(z for q,z in runs).encode(),mtime=0))
    result=dict(name=name,cases=len(runs),sha256=hashlib.sha256(raw).hexdigest(),rtl=bench.mark(d))
    assert result['rtl']==cfg['sha256']
    (sd/'pass.json').write_text(json.dumps(result,indent=2)+'\n')
    (sd/'bare.vvp').unlink()
    print('BARE PASS',name,len(runs),flush=True)
if __name__=='__main__':
    import sys
    for arg in sys.argv[1:]:
        if arg=='mutants':negative()
        else:bare(arg)
