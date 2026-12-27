"""Emit frozen source identities and ordered Vivado jobs. Never write to the archival tree."""
import csv, hashlib, json
from pathlib import Path
BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[2]
OLD=ROOT/'04_联合优化'
def digest(b): return hashlib.sha256(b).hexdigest()
def sha(p): return digest(p.read_bytes())
def rel(p): return p.resolve().relative_to(ROOT).as_posix()
def source_map():
    entries={
      'B8':(ROOT/'common/baseline/fa350','7c547adb28f1',350),
      'exact304':(OLD/'recheck/split/exact/design','66a5291b7913',304),
      'fast304':(OLD/'recheck/split/fast/design','cdf26bac1c7b',304),
      'slim':(OLD/'results/slim/design','9a6b2fba7cf6',337),
      'guard6':(OLD/'results/guard6/design','c105de787a6f',323),
      'guard307':(OLD/'recheck/split/guard/design','d3d8a917cd98',307),
      'guard309':(OLD/'recheck/impl/g309/guard309/design','58a01d4cb453',309)}
    with (OLD/'00_交接/06_本轮实验与候选索引.csv').open() as f:
        rows=list(csv.DictReader(f))
    cores={}
    for key,(folder,prefix,cycles) in entries.items():
        files=(folder/'synth.f').read_text().strip().splitlines()
        assert len(files)==len(set(files))==9 and all(f.startswith('rtl/') and '..' not in f for f in files)
        hashes={f:sha(folder/f) for f in files}
        nine=digest(b''.join(bytes.fromhex(hashes[f]) for f in files))
        assert nine.startswith(prefix) and {r['九源SHA256'] for r in rows if r['候选']==key}=={nine}
        default=int(key!='B8')
        assert f'module flash_attention_top #(parameter EXP_MODE={default})' in (folder/files[-1]).read_text()
        assert sha(folder/'design.xdc')=='74e65c426bfa1b1c99e02accaa8b203871e59156f3439827cb1fae6b06fbe29e'
        cores[key]=dict(src=rel(folder),order=files,hashes=hashes,nine=nine,
                        synth_f=sha(folder/'synth.f'),default_EXP_MODE=default,cycles=cycles)
    shells={}
    for key,src,expected in [
        ('orig','integration/impl/shell.sv','906fb46700f91a90eaca1fbeab08eecc633d04567e0980b6fafea5f4a483ccf5'),
        ('overlap','recheck/overlap/shell.sv','1e4fd89260b400597f77f3d3d7f6c02f3eac9d7837790b84a490bf408c04b86f')]:
        p=OLD/src
        assert sha(p)==expected and 'flash_attention_top #(.EXP_MODE(1)) dut(' in p.read_text()
        shells[key]=dict(src=rel(p),sha256=expected)
    return cores,shells
def make():
    cores,shells=source_map()
    periods={'11p5':11.5,'12':12,'14':14}
    ref=ROOT/'common/baseline/fa350/design.xdc'
    constraints={}
    for token,ns in periods.items():
        b=ref.read_bytes().replace(b'-period 14.000', f'-period {ns:.3f}'.encode())
        source=OLD/({'11p5':'recheck/impl/guard_115/guard/fresh11.5/design','12':'recheck/impl/guardShell12/impl','14':'results/slim/design'}[token])/'design.xdc'
        assert b==source.read_bytes()
        constraints[token]=dict(src=rel(source),sha256=digest(b),ns=ns)
    points="""guard307_bare_11p5 slim_bare_14 exact304_bare_14 guard309_bare_11p5
    guard6_overlap_12 guard307_orig_12 fast304_bare_14 guard6_bare_12 guard307_bare_12
    guard309_bare_12 B8_bare_14 guard6_bare_14 guard307_bare_14 guard6_orig_12 guard307_overlap_12""".split()
    assert len(set(points))==len(points)==15
    jobs=[]
    for rnd,threads in [('r1',4),('r2',4),('r3',1)]:
        for point in points:
            core,scope,t=point.split('_')
            top='flash_attention_top' if scope=='bare' else 'fa_sram_top'
            cmd=['vivado','-mode','batch','-source','impl.tcl','-tclargs',scope,f'{periods[t]:.3f}',str(threads)]
            jobs.append(dict(id=rnd+'/'+point,round=rnd,point=point,core=core,scope=scope,period=t,ns=periods[t],threads=threads,top=top,cmd=cmd,
                        designated=rnd=='r1',dcp=f'runs/{rnd}/{point}/final.dcp'))
    return dict(cores=cores,shells=shells,constraints=constraints,part='xc7a35tcpg236-1',
              build='Vivado 2025.2 build 6299465',mode='out_of_context',HD_CLK_SRC='BUFGCTRL_X0Y16',
              EXP_MODE=1,language='read_verilog -sv',user_macros=[],flatten_hierarchy='none',directive='Default',
              jobs=jobs)
if __name__=='__main__':
    plan=make()
    with (BASE/'plan.json').open('x') as f:json.dump(plan,f,ensure_ascii=False,indent=2)
    print(len(plan['jobs']),sha(BASE/'plan.json'))
