"""Pinned v2 original nine-source identities. Paths relative to FlashAttention_Independent."""
from pathlib import Path
import hashlib, json, re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = ROOT/'common/baseline/fa350'
T = ROOT.parent/'大作业材料整合/code'
TOOLS = ROOT.parent/'fpga/.local/bin'
V = TOOLS/'vvp'
IV = TOOLS/'iverilog'
S = T/'rtl/simple_sram_8port.v'
TB = T/'tb/tb_flash_attention.v'
ORDER = ['rtl/'+i for i in ('exp_rom_lut.v','exp_rom_base2.v','opt_exp_lane.v','opt_sm.v','p3_inv_unit.v','div.sv','wave.sv','direct4.sv','course381.sv')]
C = dict(B8=350,exact304=304,fast304=304,guard307=307,guard309=309,guard6=323,slim=337,rapid=320,tiny=337)

def check(ok,what):
    if not ok: raise ValueError(what)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def file_sha(path):
    return sha(path.read_bytes())

def sources(row):
    return [ROOT/row['design']/x for x in ORDER]

def measure(name,tag):
    design = {'B8':BASE,'exact304':'recheck/split/exact/design','fast304':'recheck/split/fast/design',
              'guard307':'recheck/split/guard/design','guard309':'recheck/impl/g309/guard309/design'}.get(name,f'results/{name}/design')
    d = ROOT/'04_联合优化'/design
    check((d/'synth.f').read_text().splitlines()==ORDER,name+' synth.f order')
    h = {f:file_sha(d/f) for f in ORDER}
    rtl_sha = sha(b''.join(bytes.fromhex(x) for x in h.values()))
    check(rtl_sha==tag,name+' nine-source identity')
    default = int(name not in ('B8','tiny'))
    m = re.findall(r'module\s+flash_attention_top\s*#\s*\(\s*parameter\s+EXP_MODE\s*=\s*(\d+)\s*\)',(d/ORDER[-1]).read_text())
    check(m==[str(default)],(name,m))
    model = {'B8':'base2','exact304':'base2','tiny':'curve10'}.get(name,'wide_eq')
    return dict(design=str(d.relative_to(ROOT)),top='flash_attention_top',cycles=C[name],model=model,
        drop={'base2':None,'curve10':10,'wide_eq':11}[model],default_exp_mode=default,exp_mode=1,
        binding='default' if default else 'explicit',rtl_sha256=rtl_sha,synth_f_sha256=file_sha(d/'synth.f'),sources=h)

def load():
    rows=json.loads((HERE/'candidates.json').read_text())
    check(list(rows)==list(C),'candidate names')
    for n,r in rows.items():
        check(measure(n,r['rtl_sha256'])==r and list(r['sources'])==ORDER,n+' metadata')
    return rows

if __name__=='__main__':
    import csv
    csvfile=next((ROOT/'04_联合优化/00_交接').glob('06_*.csv'))
    with csvfile.open() as f:
        rows=list(csv.DictReader(f))
    out={}
    for n in C:
        row=next(r for r in rows if r['候选']==n and r['九源SHA256'])
        entry=measure(n,row['九源SHA256'])
        check((csvfile.parent.parent/row['源码']).resolve()==ROOT/entry['design'],n+' origin')
        check(int(row['核拍'])==C[n],n+' cycles')
        print(n,entry['rtl_sha256'][:12],row['核拍'],entry['binding'])
        out[n]=entry
    with (HERE/'candidates.json').open('x') as f: json.dump(out,f,indent=2,ensure_ascii=False); f.write('\n')
    load()
