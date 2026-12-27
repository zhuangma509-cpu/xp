"""Cold starts of the untouched course top and SRAM. Only the candidate's synth.f and two course files."""
import json,subprocess,hashlib,numpy as np,gzip,sys,tempfile,os,concurrent.futures as cf
from pathlib import Path
R = Path(__file__).resolve().parent
U = R.parents[1]
A = U.parent
B = A/'common/baseline/fa350'
T = A.parent/'大作业材料整合/code'
CANDIDATES = {k:(R.parent/'split'/k,c) for k,c in [('fast',304),('guard',307),('exact',304)]}
CANDIDATES['guard309']=(R.parent/'impl/g309/guard309',309)
def digest(blob):return hashlib.sha256(blob).hexdigest()
def sha(p):return digest(p.read_bytes())
def sources(key):
    folder=CANDIDATES[key][0]/'design'
    files=[folder/x for x in (folder/'synth.f').read_text().splitlines()]
    assert len(set(files))==len(files)==9
    return files
def run(cmd,cwd,limit=15):
    r=subprocess.run([str(z) for z in cmd],cwd=cwd,stderr=subprocess.STDOUT,stdout=subprocess.PIPE,timeout=limit)
    msg=r.stdout.decode()
    if r.returncode or any(i in msg.upper() for i in ['FAIL','FATAL','ERROR','WARNING']):
        raise RuntimeError((cmd[:2],r.returncode,msg[:1600]))
    return msg
def words(x):
    return ''.join(f'{int(n):04x}\n' for n in x.ravel())
def dataset():
    sys.path.insert(0,str(U/'numeric'))
    import model
    public,_=model.ref.public()
    extra=A/'02_数值计算/audit/unequal/base2'
    one=np.stack([np.frombuffer(bytes.fromhex((extra/f'{k}.mem').read_text()),'>u2').reshape(16,32) for k in 'qkv'])
    x=np.concatenate([public,model.stress(),one[None]]).astype(np.int64)
    assert x.shape==(1233,3,16,32)
    yb=model.ref.integer(x)
    yw=model.integer(x,'wide_eq',11)
    return x,yb,yw
def main():
    dst=R/sys.argv[1]
    assert dst.parent==R
    dst.mkdir()
    files={'rtl/simple_sram_8port.v':'tb/simple_sram_8port.v','tb/tb_flash_attention.v':'tb/tb_flash_attention.v',
           **{f'build/{i}.mem':f'data/sample/{i}.mem' for i in 'qkv'}}
    for k,z in files.items():assert (T/k).read_bytes()==(B/z).read_bytes()
    x,yb,yw=dataset()
    for j,i in enumerate('qkv'):
        assert bytes.fromhex((T/f'build/{i}.mem').read_text())==x[0,j].astype('>u2').tobytes()
    encode=lambda m:digest(m.astype('>u2').tobytes())
    info=dict(teacher={k:sha(T/k) for k in files},x=encode(x),base2=encode(yb),wide_eq=encode(yw),
              first_diff=int(np.count_nonzero(yb[0]!=yw[0])),
              teacher_expected_exists=(T/'build/expected.mem').exists(),
              versions={k:subprocess.run([k,'-V'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True).stdout.splitlines()[0] for k in ('iverilog','vvp')},
              models={str(i.relative_to(A)):sha(i) for i in (B/'integer.py',A/'common/golden/reference.py',U/'numeric/model.py')})
    (dst/'source.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n')
    def test(name):
        base,c=CANDIDATES[name]
        expected=yb if name=='exact' else yw
        assert expected.astype('>u2').tobytes()==(base/'teacher/actual.u16be').read_bytes()
        rtl=sources(name)
        src={i.name:sha(i) for i in rtl}
        with tempfile.TemporaryDirectory(dir=dst) as d:
            work=Path(d)
            b=work/'build'
            b.mkdir()
            cmd=['iverilog','-g2012','-s','tb_flash_attention','-o','dut.vvp',*rtl,T/'rtl/simple_sram_8port.v',T/'tb/tb_flash_attention.v']
            (dst/f'{name}.compile').write_text(' '.join(map(str,cmd))+'\n'+run(cmd,d)+'vvp -N dut.vvp\n')
            with gzip.open(dst/f'{name}.log.gz','wt') as log, (dst/f'{name}.u16be').open('wb') as out:
                for i,a in enumerate(x):
                    for j,k in enumerate('qkv'):
                        (b/f'{k}.mem').write_bytes((T/f'build/{k}.mem').read_bytes() if i==0 else words(a[j]).encode())
                    (b/'expected.mem').write_text(words(expected[i]))
                    result=b/'rtl_output.mem'
                    result.unlink(missing_ok=True)
                    msg=run(['vvp','-N','dut.vvp'],d)
                    assert msg.count(f'PASS: all 512 output words match golden ({c} compute cycles)')==1,(i,msg[:1000])
                    value=bytes.fromhex(result.read_text())
                    assert value==expected[i].astype('>u2').tobytes(),(name,i)
                    log.write(f'ID {i} SHA {digest(value)}\n'+msg)
                    out.write(value)
                    if (i+1)%400==0: print(name,i+1,flush=True)
        assert src=={i.name:sha(i) for i in rtl} and info['teacher']=={k:sha(T/k) for k in files}
        actual=sha(dst/f'{name}.u16be')
        assert actual==encode(expected)
        summary=dict(cycles=c,frames=len(x),words=expected.size,rtl=src,actual=actual)
        (dst/f'{name}.json').write_text(json.dumps(summary,indent=2)+'\n')
        print('PASS',name,c,actual,flush=True)
    with cf.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(test,CANDIDATES))
if __name__=='__main__':main()
