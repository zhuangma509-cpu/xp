#!/usr/bin/env python3
"""Recheck source identities, mapped cells, per-memory instance names, and write TSVs."""
from collections import Counter
from pathlib import Path
from dcp import inspect
from hashlib import sha256
import os, json, csv, re, gzip

os.chdir(Path(__file__).resolve().parent)
OUT = Path(os.environ.get('MAP_RUN','.'))
assert OUT.resolve().is_relative_to(Path.cwd())
BASELINE = Path('../../common/baseline/fa350')
CASES = 'B8 ram_kv ram_kv_fold ram_shared ram_xor ram_flat ram_shared_xor_flat ps d8 nr8 ecoPlain ecoCtrl ecoSplit eco guard6 rapid wide320 d d12 d8qp exact325 exact321 exact320 eco4 guard4 tiny'.split()
def write(name, rows):
    if not rows: return
    with (OUT/name).open('w') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def digest(path): return sha256(path.read_bytes()).hexdigest()
def getcells(d): return Counter(d['num_cells_by_type'])
def summarize(c):
    return dict(lut=sum(c['LUT'+str(i)] for i in range(1,7)), ff=sum(v for k,v in c.items() if k.startswith('FD')),
                ram32m=c['RAM32M'], ram64m=c['RAM64M'], ram_m=c['RAM32M']+c['RAM64M'],
                srl=sum(v for k,v in c.items() if k.startswith('SRL')), carry4=c['CARRY4'],
                inv=c['INV'], muxf7=c['MUXF7'], muxf8=c['MUXF8'], dsp=c['DSP48E1'],
                bram=sum(v for k,v in c.items() if k.startswith('RAMB')))
def audit(case, work):
    config = json.loads((work/'run.json').read_text())
    assert config['exit']==0 and config['nice']>=12 and len(config['cores'])==1
    assert config['mem_kib']>=5*1024*1024
    ident = config['identity']
    root = BASELINE if case=='B8' else Path('../results')/case/'design'
    assert all(digest(root/p)==key for p,key in ident['rtl'].items())
    assert digest(work/'map.ys')==ident['ys']
    inp = (work/'map.ys').read_text().splitlines()
    rtl = (root/'synth.f').read_text().split()
    assert rtl==(BASELINE/'synth.f').read_text().split() and len(rtl)==9
    assert inp[:2]==['read_verilog -sv -DSYNTHESIS '+' '.join(str(root/path) for path in rtl),
                     'chparam -set EXP_MODE 1 flash_attention_top']
    assert inp[2]=='hierarchy -check -top flash_attention_top'
    if work.parent.name=='cases':
        assert inp[3:7]==['blackbox *wave *opt_sm*','setattr -mod -set keep_hierarchy 1 satdiv',
                          'synth_xilinx -family xc7 -top flash_attention_top -noiopad -noclkbuf -flatten',
                          'check -assert']
    else:
        assert inp[3:6]==['setattr -mod -unset top flash_attention_top',
                          'synth_xilinx -family xc7 -top satdiv -noiopad -noclkbuf -flatten',
                          'check -assert']
    stat = json.loads((work/'stat.json').read_text())
    assert stat['creator']==config['version']
    with gzip.open(work/'output.log.gz','rt') as f: log = f.read()
    assert 'Found and reported 0 problems.' in log and 'End of script.' in log and 'ERROR:' not in log
    assert not re.search(r'^Warning: (?!Replacing memory )',log,re.M), case
    return stat, (ident['yosys'],ident['abc'])
def vendor():
    """Read existing, version- and SHA-matched synthesis reports. No vendor program invoked."""
    records,grouped,banks,hidden=[],[],[],[]
    for case in CASES:
        here = Path('../results')/case
        folder = Path('../../../work/nz/fa_verify/physical/sync350') if case=='B8' else here/'ooc'
        report = folder/'synth/route_util_hier.rpt'
        if not report.exists(): continue
        dcp=folder/'synth.dcp'
        if case=='B8':
            sources = {k:v for v,k in (s.split() for s in (folder/'sources.sha256').read_text().splitlines())}
            outputs = {k:v for v,k in (s.split() for s in (folder/'outputs.sha256').read_text().splitlines())}
            for filename in [*(BASELINE/'synth.f').read_text().split(),'design.xdc']:
                assert digest(folder/filename)==sources[filename]==digest(BASELINE/filename)
            assert digest(dcp)==outputs['./synth.dcp'] and digest(report)==outputs['./synth/route_util_hier.rpt']
            log=folder/'run.log'
        else:
            manifest = json.loads((folder/'inputs.json').read_text())
            assert manifest['EXP_MODE']==1
            for file,key in manifest['sha256'].items():
                assert digest(here/'design'/file)==key,(case,file)
            log=folder/'vivado.log'
        assert 'Command: synth_design -top flash_attention_top -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none -generic EXP_MODE=1' in log.read_text().splitlines(),case
        text = report.read_text()
        assert 'Vivado v.2025.2' in text and 'xc7a35tcpg236-1' in text and 'Synthesized' in text
        instances={}
        for line in text.splitlines():
            parts=[s.strip() for s in line.split('|')[1:-1]]
            if len(parts)==10 and parts[2].isdigit():
                instances[parts[0]]=list(map(int,parts[2:]))
        total = instances['flash_attention_top']
        scope = ['(flash_attention_top)','(core)','array','sm']+[f'math[{i}].unit' for i in range(4)]
        assert total==[a+b for a,b in zip(instances['(flash_attention_top)'],instances['core'])]
        remainder=[v-sum(instances[k][i] for k in scope) for i,v in enumerate(total)]
        assert all(x>=0 for x in remainder)
        instances['unlisted_by_difference']=remainder
        if dcp.exists():
            row,parts,pv=inspect(case,dcp,total,remainder)
            if case in ('eco','eco4','guard4','guard6','rapid'):
                assert (row['pv_lut'],row['pv_ff'],row['pv_dsp'])==(132,196,4)
                assert remainder==[132,132,0,0,196,0,0,4]
            grouped.append(row)
            banks.extend(parts)
            hidden.extend(pv)
        for k in ['flash_attention_top']+scope+['unlisted_by_difference']:
            numbers=dict(zip('lut logic lutram srl ff ramb36 ramb18 dsp'.split(),instances[k]))
            assert numbers['lut']==numbers['logic']+numbers['lutram']+numbers['srl']
            records.append(dict(case=case,instance=k,**numbers,report=str(report),sha256=digest(report)))
    write('vivado_synth.tsv',records)
    write('edif.tsv',grouped)
    write('edif_memories.tsv',banks)
    write('edif_pv.tsv',hidden)
def main():
    summary, parts, units, hashes = [], [], [], set()
    for name in CASES:
        work = OUT/'cases'/name
        if not (work/'output.log.gz').exists(): continue
        stat, pair = audit(name,work)
        hashes.add(pair)
        mod = stat['modules']
        assert set(mod)=={r'\flash_attention_top',r'\satdiv'},name
        top = getcells(mod[r'\flash_attention_top'])
        div = getcells(mod[r'\satdiv'])
        n = top.pop('satdiv')
        assert n==4
        assert sum(v for k,v in top.items() if k.endswith(r'\wave'))==1
        assert sum(v for k,v in top.items() if r'\opt_sm\E=' in k and k.endswith('00000001'))==1
        c = getcells(stat['design'])
        assert top+Counter({k:n*v for k,v in div.items()})==c
        assert all(k in ('RAM32M','RAM64M') for k in c if k.startswith('RAM')),name
        assert not any(k.startswith('$') and not k.startswith('$paramod') for k in c)
        region = summarize(top)
        summary.append(dict(case=name,**summarize(c),without_div_lut=region['lut'],
                            without_div_ff=region['ff']))
        units.append(dict(case=name,scope='kept_satdiv',**summarize(div)))
        for key in ('RAM32M','RAM64M'):
            paths = (work/(key+'.txt')).read_text().splitlines()
            assert len(set(paths))==len(paths)==c[key]
            counts = Counter(re.sub(r'\.\d+\.\d+$','',p.split('/',1)[1]) for p in paths)
            for mem,num in sorted(counts.items()): parts.append(dict(case=name,memory=mem,primitive=key,count=num))
    for name in CASES:
        work = OUT/'unit'/name
        if not (work/'output.log.gz').exists(): continue
        stat, pair = audit(name,work)
        hashes.add(pair)
        assert set(stat['modules'])=={r'\satdiv'}
        units.append(dict(case=name,scope='satdiv_only',**summarize(getcells(stat['modules'][r'\satdiv']))))
    assert len(hashes)==1
    write('resources.tsv',summary)
    write('memories.tsv',parts)
    write('dividers.tsv',units)
    table={r['case']:r for r in summary}
    pairs = [('B8',k) for k in CASES[1:10]]
    pairs += [('ram_kv','ram_kv_fold'),('ram_kv_fold','ram_shared'),('d8','nr8'),
              ('ecoCtrl','ecoSplit'),('ecoCtrl','eco'),('ecoSplit','eco'),('wide320','rapid')]
    changes=[]
    for before,after in pairs:
        if before not in table or after not in table: continue
        d = {k:table[after][k]-v for k,v in table[before].items() if k!='case'}
        changes.append(dict(before=before,after=after,**d))
    write('changes.tsv',changes)
    vendor()
    print('checked',len(summary),'regions,',len(parts),'memory groups,',len(units),'divider entries')
if __name__=='__main__': main()
