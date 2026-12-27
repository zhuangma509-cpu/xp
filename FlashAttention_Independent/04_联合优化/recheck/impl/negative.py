"""Two falsifiable tests on guard309 copied sources. Run teacher sample without defparam."""
from pathlib import Path
import json, shutil, subprocess, re, hashlib
from verify import ROOT,P,bench,load,mark,nine,sha,SOURCES
d=ROOT/'g309/guard309'
src=d/'design'
assert nine(mark(src))=='58a01d4cb453ee47a9c64ea656c88fb5e7a1e3a5e54eaa4eac0b8b79f212cb4e'
q=[]
for label,before,after in [('lag','PIPE_END=16\'haaaa','PIPE_END=16\'ha492'),
   ('tie','wire full_tie=(den[16]==21\'d1048560)','wire full_tie=1\'b0 && (den[16]==21\'d1048560)')]:
    folder=Path.cwd()/label
    folder.mkdir()
    old=(src/'rtl/div.sv').read_text()
    assert old.count(before)==1
    (folder/'div.sv').write_text(old.replace(before,after))
    files=[folder/'div.sv' if f=='rtl/div.sv' else src/f for f in SOURCES]+[bench.B/'tb/simple_sram_8port.v',bench.B/'tb/tb_flash_attention.v']
    bench.run(folder,['iverilog','-g2012','-s','tb_flash_attention','-o','sim.vvp',*files],folder/'compile.log')
    for i in range(19):
        case=folder/f'id{i}'
        b=case/'build'
        b.mkdir(parents=True)
        for n,words in [('inputs',1536),('expected',512)]:
            z=(d/f'sweep/{n}.u16be').read_bytes()[i*words*2:(i+1)*words*2]
            for j,k in enumerate('qkv' if n=='inputs' else ['expected']):
                raw=z[j*1024:(j+1)*1024].hex()
                (b/(k+'.mem')).write_text(''.join(raw[a:a+4]+'\n' for a in range(0,2048,4)))
        v=['vvp','-N',folder/'sim.vvp']
        out=subprocess.run(v,cwd=case,text=True,capture_output=True,timeout=20)
        log=out.stdout+out.stderr
        (case/'sim.log').write_text(' '.join(map(str,v))+'\n'+log)
        if out.returncode==0:
            assert 'PASS: all 512 output words match golden (309 compute cycles)' in log
            continue
        assert 'PASS:' not in log and re.search(r'FAIL: (?:O\[|\d+ of 512 output words differ)',log),log[:600]
        bad=next(l for l in log.splitlines() if l.startswith('FAIL:'))
        row=dict(label=label,id=i,exit=out.returncode,first=bad,mutant=sha(folder/'div.sv'))
        print(row);q.append(row)
        break
    else:raise ValueError('not caught '+label)
    (folder/'sim.vvp').unlink()
assert len(q)==2
Path('negative.json').write_text(json.dumps(q,indent=2))
