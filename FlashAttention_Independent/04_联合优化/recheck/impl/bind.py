"""Teacher's unmodified unparameterized instance. Design copies differ by one byte."""
from pathlib import Path
import concurrent.futures as cf
import subprocess, sys, gzip, hashlib, shutil, json, re
from verify import ROOT,P,bench,load,mark,nine,sha,SOURCES,restore
teacher=P.parents[1]/'大作业材料整合/code'
tb=teacher/'tb/tb_flash_attention.v'
ram=teacher/'rtl/simple_sram_8port.v'
def run(key,jobs):
    assert key in ('tiny','exact320')
    d=restore(key)
    a=P/'results'/key
    c=load(a/'config.json')
    x,y=bench.data(c['recipe']['mode'])
    f=a/'teacher/actual.u16be'
    assert y.astype('>u2').tobytes()==f.read_bytes()
    t0={p.name:sha(p) for p in [tb,ram]}
    assert all(t0[n]==sha(bench.B/'tb'/n) for n in t0)
    assert 'flash_attention_top dut (' in tb.read_text()
    for name,arr in zip('qkv',x[0],strict=True):
        assert bytes.fromhex((teacher/'build'/(name+'.mem')).read_text())==arr.astype('>u2').tobytes()
    for mode in [0,1]:
        path=d.parent/f'default{mode}'
        path.mkdir()
        design=path/'design'
        shutil.copytree(d,design)
        top=design/'rtl/course381.sv'
        assert top.read_bytes().count(b'parameter EXP_MODE=0')==1
        if mode:
            top.write_bytes(top.read_bytes().replace(b'parameter EXP_MODE=0',b'parameter EXP_MODE=1'))
            assert sum(a!=b for a,b in zip((d/'rtl/course381.sv').read_bytes(),top.read_bytes(),strict=True))==1
        h=mark(design)
        assert [k for k,v in h.items() if v!=c['sha256'][k]]==(['rtl/course381.sv'] if mode else [])
        (path/'source.json').write_text(json.dumps(dict(teacher=t0,sha256=h,nine=nine(h),parent=nine(c['sha256']),default=mode,expected_sha256=sha(f)),indent=2))
        bench.run(path,['iverilog','-g2012','-s','tb_flash_attention','-o','sim.vvp',*[design/p for p in SOURCES],ram,tb],path/'compile.log')
        def sample(i):
            root=path/f'id{i}'
            b=root/'build';b.mkdir(parents=True)
            for k,arr in zip(['q','k','v','expected'],[*x[i],y[i]],strict=True):bench.mem(b/(k+'.mem'),arr)
            if i==0:
                for n in 'qkv':shutil.copyfile(teacher/'build'/(n+'.mem'),b/(n+'.mem'))
            cmd=['vvp','-N',path/'sim.vvp']
            p=subprocess.run(cmd,cwd=root,capture_output=True,text=True,timeout=60)
            log=' '.join(map(str,cmd))+'\n'+p.stdout+p.stderr
            (root/'sim.log').write_text(log)
            actual=bytes.fromhex((b/'rtl_output.mem').read_text())
            expect=y[i].astype('>u2').tobytes()
            assert len(actual)==len(expect)==1024
            bad=[j for j in range(512) if actual[j*2:j*2+2]!=expect[j*2:j*2+2]]
            first=None
            if bad:
                off=bad[0]*2;first=[bad[0],expect[off:off+2].hex(),actual[off:off+2].hex()]
            if mode:
                assert p.returncode==0 and not bad and 'FAIL:' not in log and log.count(f"PASS: all 512 output words match golden ({c['cycles']} compute cycles)")==1
            else:
                assert p.returncode and bad and f'FAIL: {len(bad)} of 512 output words differ from golden' in log
            if i:shutil.rmtree(root)
            return actual,f'FRAME {i} INPUT {hashlib.sha256(x[i].astype(">u2").tobytes()).hexdigest()}\n{log}',dict(status=p.returncode,mismatches=len(bad),first=first)
        with cf.ThreadPoolExecutor(max_workers=jobs) as pool:
            results=list(pool.map(sample,range(len(x) if mode else 1)))
        raw=b''.join(r[0] for r in results)
        if mode:assert raw==f.read_bytes()
        (path/'actual.u16be').write_bytes(raw)
        (path/'log.gz').write_bytes(gzip.compress(''.join(r[1] for r in results).encode(),mtime=0))
        meta=dict(key=key,mode=mode,frames=len(results),words=len(raw)//2,cycles=c['cycles'] if mode else None,
            bad_words=sum(r[2]['mismatches'] for r in results),sample=results[0][2],actual=sha(path/'actual.u16be'),nine=nine(h))
        assert mark(d)==c['sha256']==mark(a/'design') and mark(design)==h
        assert t0=={p.name:sha(p) for p in [tb,ram]}
        (path/'result.json').write_text(json.dumps(meta,indent=2))
        print('TEACHER_DIRECT',meta,flush=True)
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
