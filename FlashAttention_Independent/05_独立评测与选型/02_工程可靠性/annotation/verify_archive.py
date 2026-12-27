"""Read-only integrity and result cross-check. Run from the directory containing README.md."""
from pathlib import Path
import csv,hashlib,json,re
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_text())
def rows(p):
    with open(p) as f:return list(csv.DictReader(f))
for marker in ['evidence.sha256','census/references.sha256','ordinary/fixtures.sha256','xcorr/inputs.sha256','../native/libraries.sha256']:
    p=Path(marker); lines=p.read_text().splitlines()
    for q in lines:
        h,n=q.split('  ',1)
        assert digest(Path(n))==h,n
    print('verified',marker,len(lines))
for p in Path('.').glob('*/scripts.sha256'):
    for ln in p.read_text().splitlines():
        h,n=ln.split('  ',1)
        src=Path(n)
        if p.parent.name in ('score','audit') and src.name=='results.py':src=p.parent/src
        assert digest(src)==h,(p,src)
for target in re.findall(r'\]\(([^)]+)\)',Path('README.md').read_text()):
    if not target.startswith('https://'):assert Path(target).exists(),target
n=0
for p in sorted(Path('scored').glob('*')):
    if p.suffix in ('.csv','.json'):
        assert p.read_bytes()==(Path('scored_repeat')/p.name).read_bytes()
        n+=1
assert n==11
clock=rows('census/clock_pins.csv')
assert len(clock)==len(set(k['name'] for k in clock))==10207
assert sum(int(k['STA_rows']) for k in clock)==48019
assert sum(k['slow_period']=='1' for k in clock)==1558
assert all((k['bel'].endswith('5FF'))==(k['slow_period']=='1') for k in clock)
assert all((k['slow_period'],k['slow_width'])==(k['fast_period'],k['fast_width']) for k in clock)
assert all([k[0] for k in f['unclosed']]==['DELAYFILE','CELL','DELAY'] for f in load('census/structure.json'))
assert len(rows('scored/direct.csv'))==17
cmd=rows('scored/commands.csv')
assert len(cmd)==148
for r in cmd:
    assert Path(r['command_log']).is_file()
    if r['sim']=='0' and r['elab']=='0':
        assert 'SW Build 6299465' in (Path(r['command_log']).parent/'sim.log').read_text()
replays=[r for r in rows('scored/mux.csv') if r['case'].startswith('mux_reset/t0_')]
assert len(replays)==18
assert sum(int(z['total']) for z in replays)==14544 and sum(int(z['X']) for z in replays)==1308
assert all(z['misses']=='0' and z['invalid_pre']=='0' for z in replays)
print('11 score files reproduced; 148 recorded runs; 10,207 clock pins; 14,544 calibrated observations.')
