"""Original teacher files, nine candidate sources, one independent vvp process per case."""
from pathlib import Path
import sys,json,tempfile,concurrent.futures as cf,gzip,numpy as np,subprocess,re,os
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'review'))
from teacher import B,T,U,sha,digest,words,run,dataset
from collections import OrderedDict
SPECS={'guard6':323,'slim':337,'rapid':320}
REVIEW=R.parent/'review/direct'
def evidence():
    files={'rtl/simple_sram_8port.v':'tb/simple_sram_8port.v','tb/tb_flash_attention.v':'tb/tb_flash_attention.v',
           **{f'build/{i}.mem':f'data/sample/{i}.mem' for i in 'qkv'}}
    for k,v in files.items():assert (T/k).read_bytes()==(B/v).read_bytes(),k
    x,base,y=dataset()
    for j,k in enumerate('qkv'):assert bytes.fromhex((T/f'build/{k}.mem').read_text())==x[0,j].astype('>u2').tobytes()
    expected=y.astype('>u2').tobytes()
    reference=json.loads((REVIEW/'source.json').read_text())
    assert reference['x']==digest(x.astype('>u2').tobytes()) and reference['wide_eq']==digest(expected)
    assert reference['teacher']=={k:sha(T/k) for k in files}
    assert all(sha(U.parent/k)==v for k,v in reference['models'].items())
    compared=[U/'results'/k/'teacher/actual.u16be' for k in SPECS]+[REVIEW/(k+'.u16be') for k in ['fast','guard','guard309']]
    for p in compared:assert p.read_bytes()==expected,p
    return x,y,dict(input_sha256=reference['x'],teacher=reference['teacher'],integer=reference['models'],
                checks={str(i.relative_to(U)):sha(i) for i in compared},teacher_expected=(T/'build/expected.mem').exists(),
                versions={k:subprocess.run([k,'-V'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True).stdout.splitlines()[0] for k in ('iverilog','vvp')})
def sources(k):
    base=U/'results'/k
    d=base/'design'
    cfg=json.loads((base/'config.json').read_text())
    assert cfg['recipe']['mode']=='wide_eq' and cfg['cycles']==SPECS[k]
    rtl=[d/f for f in (d/'synth.f').read_text().splitlines()]
    assert len(set(rtl))==len(rtl)==9
    assert all(sha(d/f)==v for f,v in cfg['sha256'].items())
    assert re.search(r'module\s+flash_attention_top\s*#\(parameter EXP_MODE=1\)',(d/'rtl/course381.sv').read_text())
    return rtl
def manifest(k):
    files=sources(k)
    return dict(nine=digest(b''.join(bytes.fromhex(sha(f)) for f in files)),sources={str(p.relative_to(U)):sha(p) for p in files})
def main():
    assert __debug__
    dst=R/sys.argv[1]
    assert dst.parent==R
    dst.mkdir()
    x,y,info=evidence()
    n=int(os.environ.get('SHARDS','7'))
    assert 1<=n<=len(x)
    info.update(shards=n,model='wide_eq',pv_drop=11)
    (dst/'source.json').write_text(json.dumps(info,indent=2,ensure_ascii=False)+'\n')
    expected=y.astype('>u2').tobytes()
    old={k:manifest(k) for k in SPECS}
    with tempfile.TemporaryDirectory(dir=dst) as tmp:
        tmp=Path(tmp)
        for k in SPECS:
            cmd=['iverilog','-g2012','-s','tb_flash_attention','-o',k+'.vvp',*sources(k),T/'rtl/simple_sram_8port.v',T/'tb/tb_flash_attention.v']
            msg=run(cmd,tmp)
            (dst/(k+'.compile')).write_text(' '.join(map(str,cmd))+'\n'+msg+f'vvp -N ../{k}.vvp\n')
        def process(job):
            k,z=job
            cwd=tmp/(k+str(z))
            b=cwd/'build'
            b.mkdir(parents=True)
            lo=z*len(x)//n; hi=(z+1)*len(x)//n
            logs=[];raw=bytearray()
            for i in range(lo,hi):
                for j,name in enumerate('qkv'):
                    f=f'{name}.mem'
                    (b/f).write_bytes((T/'build'/f).read_bytes() if i==0 else words(x[i,j]).encode())
                (b/'expected.mem').write_text(words(y[i]))
                out=b/'rtl_output.mem'
                out.unlink(missing_ok=True)
                msg=run(['vvp','-N',f'../{k}.vvp'],cwd,30)
                assert msg.count(f'PASS: all 512 output words match golden ({SPECS[k]} compute cycles)')==1,(k,i,msg[:300])
                data=bytes.fromhex(out.read_text())
                assert data==expected[i*1024:(i+1)*1024],(k,i)
                logs.append(f'ID {i} SHA {digest(data)}\n'+msg)
                raw.extend(data)
                if i==lo+50:print(k,z,'51 done',flush=True)
            print(k,lo,hi,'PASS',flush=True)
            return k,z,''.join(logs),bytes(raw)
        jobs=[(k,z) for z in range(n) for k in SPECS]
        with cf.ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            shards={(k,z):(text,data) for k,z,text,data in pool.map(process,jobs)}
    for k,c in SPECS.items():
        text=''.join(shards[k,z][0] for z in range(n))
        data=b''.join(shards[k,z][1] for z in range(n))
        assert data==expected and old[k]==manifest(k)
        assert all((U/p).read_bytes()==data for p in info['checks'])
        (dst/(k+'.log.gz')).write_bytes(gzip.compress(text.encode(),mtime=0))
        (dst/(k+'.u16be')).write_bytes(data)
        fields=dict(name=k,frames=len(x),words=y.size,cycles=c,mode='wide_eq',default=1,override=False,watcher=False,
                    actual=digest(data),**old[k])
        (dst/(k+'.json')).write_text(json.dumps(fields,indent=2,ensure_ascii=False)+'\n')
        print('FINAL PASS',k,c,len(x),y.size,digest(data),flush=True)
    assert info['teacher']=={k:sha(T/k) for k in info['teacher']}
if __name__=='__main__':main()
