"""Rebuild the existing 8-bank wrapper. Only XDC period and Tcl guard change."""
import datetime, json, re, shutil, subprocess, sys
from pathlib import Path
from verify import P, SOURCES, bench, load, mark, nine, restore, sha, audit
integration=P/'integration'
sys.path.insert(0,str(integration))
import compare as pairs

def run(d,cmd,file):
    print('RUN',d,*cmd,flush=True)
    with (d/file).open('x') as f:
        subprocess.run(cmd,cwd=d,stdout=f,stderr=subprocess.STDOUT,check=True)
    return (d/file).read_text(errors='replace')
def stream(d,src,key,cycles,p,mode='wide_eq'):
    ids=[0,147,2,1204,1232]
    assert load(src/'stream.json')['ids']==ids
    x,y=bench.data(mode)
    raw=b''.join(a[i].astype('>u2').tobytes() for i in ids for a in (x,y))
    assert raw==(src/'stream.bin').read_bytes() and sha(src/'stream.bin')==load(src/'stream.json')['raw']
    (d/'stream.bin').write_bytes(raw)
    ref=P/'signoff/stream.sv'
    sv=ref.read_text()
    if p!=14:
        for s,t in {'#7 clk':'#%d clk'%(p//2),'%14!=9':'%%%d!=%d'%(p,p//2+2),'%14!=7':'%%%d!=%d'%(p,p//2),'%14!=5':'%%%d!=%d'%(p,p//2-2),'#10;':'#%d;'%(p-4)}.items():
            assert sv.count(s)==1
            sv=sv.replace(s,t)
    path=d/f'stream{p}.sv';path.write_text(sv)
    run(d,['iverilog','-g2012','-s','stream',f'-Pstream.CYCLES={cycles}','-o',f'stream{p}.vvp','-f','synth.f','shell.sv',path.name],f'stream{p}.compile')
    lines=run(d,['vvp','-N',f'stream{p}.vvp'],f'stream{p}.log').splitlines()
    n=cycles+2048
    assert [l for l in lines if l.startswith('FRAME ')]==[f'FRAME {j} {4+j*n} {1540+j*n} {3+(j+1)*n} {n}' for j in range(5)]
    assert lines.count(f'PASS 5 frames interval={n} cycles')==1
    assert lines.count(f'RISING launch=+2ns read=-2ns/edge edges={5*n} output_words=2560')==1
    print('STREAM',key,p,sha(path),n,sha(d/'stream.bin'),ids,'2560 words')
def save(d,names,filename):
    (d/filename).write_text(''.join(f'{sha(d/f)}  {f}\n' for f in names))
    pairs.check_list(d,filename)
def stamp():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def impl(key,p):
    assert p in (12,14)
    src=(integration/'rapid' if key=='rapid' else integration)/'impl'
    legacy=key in ('rapid','guard6')
    if legacy:orig=restore(key)
    else:
        from split import stage_candidate
        orig=stage_candidate(key,int(sys.argv[3]))/'design'
    old=pairs.check_list(src,'inputs.sha256')
    cp=pairs.check_list(src,'checkpoints.sha256')
    if legacy:assert all(h==old[k] for k,h in mark(orig).items())
    assert all(old[k]==sha(integration/'impl'/k)==sha(integration/'rapid/impl'/k) for k in ('impl.tcl','shell.sv'))
    print('REFERENCE',key,nine(old),cp)
    d=Path.cwd()/'impl'
    d.mkdir();(d/'rtl').mkdir()
    for f in SOURCES+['synth.f','shell.sv','impl.tcl','design.xdc']:
        data=((src if f in ('impl.tcl','shell.sv') else orig)/f).read_bytes()
        if f in ('design.xdc','impl.tcl'):
            assert data.count(b'14.000')==1
            data=data.replace(b'14.000',f'{p}.000'.encode())
        (d/f).write_bytes(data)
    assert 'set sources {'+' '.join(SOURCES)+' shell.sv}' in (d/'impl.tcl').read_text()
    assert 'flash_attention_top #(.EXP_MODE(1)) dut(' in (d/'shell.sv').read_text()
    cycles=load(orig.parent/'config.json')['cycles']
    for period in dict.fromkeys((14,p)):stream(d,src,key,cycles,period)
    save(d,SOURCES+['synth.f','design.xdc','impl.tcl','shell.sv','stream.bin']+[f'stream{j}.sv' for j in dict.fromkeys((14,p))],'inputs.sha256')
    assert nine(pairs.check_list(d,'inputs.sha256'))==nine(mark(orig))
    (d/'timeline').write_text(stamp()+'\n')
    msg=run(d,['vivado','-mode','batch','-source','impl.tcl'],'console.log')
    assert 'INTEGRATION_COMPLETE' in msg.splitlines() and 'PRE_OR_CLR_COUNT 0' in msg.splitlines()
    pairs.check_list(d,'inputs.sha256')
    save(d,['synth.dcp','route.dcp','result.dcp'],'checkpoints.sha256')
    with (d/'timeline').open('a') as f:f.write(stamp()+'\nexit 0\n')
    x=audit.timing(d/'reopen/route_timing.rpt')
    assert x==audit.timing(d/'reopen/extended.rpt')
    print('REOPEN',key,p,sha(d/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
if __name__=='__main__':impl(sys.argv[1],int(sys.argv[2]))
