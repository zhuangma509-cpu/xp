"""Read-only historical controls. Failures remain failures. No watcher, no parameter override."""
from teacher import R,U,T,dataset,words,sha,run
from pathlib import Path
import numpy as np,subprocess,tempfile,json,sys
def main():
    out=R/sys.argv[1]
    assert out.parent==R
    out.mkdir()
    x,b,w=dataset()
    import model
    inputs={'guard6':w,'base8':b,'small4':model.integer(x[:1],'wide',11),'curve':model.integer(x[:1],'curve10',10)}
    summary={}
    for name,y in inputs.items():
        p=U/'results'/name/'design'
        files=[p/i for i in (p/'synth.f').read_text().splitlines()]
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            root=Path(tmp)
            build=root/'build'; build.mkdir()
            for i in 'qkv': (build/f'{i}.mem').write_bytes((T/f'build/{i}.mem').read_bytes())
            (build/'expected.mem').write_text(words(y[0]))
            cmd=['iverilog','-g2012','-s','tb_flash_attention','-o','dut.vvp',*files,T/'rtl/simple_sram_8port.v',T/'tb/tb_flash_attention.v']
            run(cmd,tmp)
            sim=subprocess.run(['vvp','-N','dut.vvp'],cwd=tmp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=12)
            (out/f'{name}.log').write_text(' '.join(map(str,cmd))+'\nvvp -N dut.vvp\n'+sim.stdout)
            raw=build/'rtl_output.mem'
            arr=np.frombuffer(bytes.fromhex(raw.read_text()),'>u2')
            assert arr.shape==(512,)
            diff=np.flatnonzero(arr!=y[0].ravel())
            if len(diff):assert sim.returncode!=0 and f'FAIL: {len(diff)} of 512 output words differ' in sim.stdout
            else:assert sim.returncode==0 and 'PASS: all 512' in sim.stdout
            summary[name]=dict(mismatch=len(diff),first_index=int(diff[0]) if len(diff) else None,
                    vvp_status=sim.returncode,rtl={v.name:sha(v) for v in files})
            print(name,len(diff),sim.returncode)
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
if __name__=='__main__':main()
