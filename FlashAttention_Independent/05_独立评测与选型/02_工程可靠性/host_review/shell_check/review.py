"""Read-only cross-check of archived host samples and the first timing divergence.
No imports from the generating experiment, no simulation and no design writes.
"""
from pathlib import Path
import collections,csv,gzip,hashlib,json,re,sys
HERE=Path(__file__).resolve().parent
H=HERE.parent; E=H.parent; D=E/'shell_diagnosis'; N=E/'native'
assert __debug__
def digest(p):
    with p.open('rb') as g:return hashlib.file_digest(g,'sha256').hexdigest()
def check_manifest(path,key):
    assert digest(path)==key
    n=0
    for line in path.read_text().splitlines():
        h,s=line.split('  ',1)
        p=(path.parent/s).resolve()
        assert p.is_relative_to(path.parent) and digest(p)==h,p
        n+=1
    return n
def table(p):return list(csv.DictReader(p.open()))
def out(name,rows):
    with (dest/name).open('x') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
def extract_taps(path):
    raw=path.read_text()
    width=int(re.search(r'wire \[(\d+):0\] taps;',raw)[1])+1
    taps=[]
    for a,b,text in re.findall(r'assign taps\[(\d+):(\d+)\] = \{(.*?)\};',raw):
        assert width-1-len(taps)==int(a)
        for value in text.split(', '):
            parts=[x or y for x,y in re.findall(r'\\([^\s]+)\s+|([^.\s]+)',value)]
            assert parts[0]=='dut'
            taps.append('/'.join(parts[1:]))
        assert width-len(taps)==int(b)
    assert len(set(taps))==len(taps)==width
    return taps
def wires(path,keep):
    edges={};banks=collections.defaultdict(set)
    for line in path.open():
        if '(INTERCONNECT ' not in line:continue
        src,dst=line.replace('\\','').split()[1:3]
        cell,pin=dst.rsplit('/',1)
        if cell in keep:
            assert (cell,pin) not in edges
            edges[cell,pin]=(src,line)
        match=re.fullmatch(r'banks\[(\d)\]\.bank_u/.+/WADR([0-6])',dst)
        if match:banks[int(match[1]),int(match[2])].add(src)
    return edges,banks
def closure(p,m):
    # Use full original SDF as an independent pin-to-pin connection source.
    # Constants and direct top-level port connections are absent from its interconnects.
    raw=(p/'cone.v').read_text()
    full=(N/'runs'/p.name/'models/post_time.v').read_text()
    mods={k:b for k,b in re.findall(r'^module (\w+)\s(.*?)^endmodule',raw,re.M|re.S)}
    assert set(mods)=={'wave','online','RAM32M_HD357','RAM32M_HD358','opt_sm','flash_attention_top','fa_sram_top'}
    for mod,body in mods.items():
        orig=re.search(r'^module '+mod+r'\s(.*?)^endmodule',full,re.M|re.S)[1]
        assert all(stmt in orig for stmt in re.split(r';\s*\n',body) if stmt.strip())
    assert re.search(r'active_reg\s+\(.*?\.Q\(busy\)',mods['flash_attention_top'],re.S)
    assert re.search(r'complete_reg\s+\(.*?\.Q\(done\)',mods['flash_attention_top'],re.S)
    assert re.search(r'host_ready_INST_0\s+\(.*?\.O\(host_ready\)',mods['fa_sram_top'],re.S)
    declared={(n,pin):src for n,cell in m['cells'].items() for pin,src in cell['inputs'].items()}
    for file in ('post_time.sdf','post_time_fast.sdf'):
        edges,banks=wires(N/'runs'/p.name/'models'/file,m['cells'])
        assert edges==wires(p/file,m['cells'])[0]
        assert {k:v[0] for k,v in edges.items()}=={k:v for k,v in declared.items() if '/' in v}
        assert len(banks)==56 and all(v=={m['bank'][f'banks[{i}]'][j]} for (i,j),v in banks.items())
        if file=='post_time.sdf':base={k:v[0] for k,v in edges.items()};b0=banks
        else:assert {k:v[0] for k,v in edges.items()}==base and b0==banks
    source=collections.defaultdict(list)
    for k,s in declared.items():
        source[k[0]].append(edges[k][0] if k in edges else s)
    def back(roots):
        active=set();q=list(roots);ports=set()
        while q:
            reg=q.pop()
            if reg in active:continue
            assert reg in source;active.add(reg)
            for f in source[reg]:
                if '/' in f:q.append(f.rsplit('/',1)[0])
                else:ports.add(f)
        return active,ports
    cells,ports=back(['dut/active_reg','dut/complete_reg'])
    assert ports=={'clk','rst_n','start',"1'b0","1'b1"}
    assert cells==set(m['cones']['busy'])|set(m['cones']['done'])
    assert len(cells)==(809 if 'guard6_' in p.name else 679)
    assert 'dut/sram_wr_mode_INST_0' in cells
    ready,rports=back(['host_ready_INST_0'])
    assert ready==set(m['cones']['host_ready'])
    assert bool('fault_reg' in ready)==('overlap' in p.name)
    return dict(point=p.name,cells=len(m['cells']),tap_count=len(m['drivers']),internal_links=len(edges),
                completion_cells=len(cells),completion_inputs=' '.join(sorted(ports)),host_ready_cells=len(ready),
                host_ready_inputs=' '.join(sorted(rports)),WADR_bits=len(banks))
def scan(tag):
    p=D/tag; n=N/'fixtures'/tag
    for line in (p/'inputs.sha256').read_text().splitlines():
        h,s=line.split('  ',1)
        if s.startswith(('../../native/fixtures/','../../native/runs/')):
            path=(p/s).resolve()
            assert path.is_relative_to(N) and digest(path)==h
    dcp=digest(E/'physical/runs/r1'/tag/'final.dcp')
    assert dcp==next(r['r1_dcp'] for r in table(H/'report/r1.csv') if r['point']==tag)
    m=json.loads((p/'map.json').read_text())
    taps=extract_taps(p/'trace.sv')
    assert taps==m['drivers']
    structs.append(closure(p,m))
    C=323 if 'guard6_' in tag else 307; O='overlap' in tag
    host=[x.split() for x in (p/'host.mem').read_text().splitlines()]
    first=next(i for i,r in enumerate(host) if r[2:4]==['1','0'])
    launch=[i for i,r in enumerate(host[:first]) if r[1]=='1']
    assert launch==[1541,3218]
    run=launch[-1]
    assert first==run+C-int(O)
    assert host[first][:6]==['1','0','1','0','600','0000']
    assert [i for i,r in enumerate(host[:first]) if r[0]=='0']==list(range(1668,1677))
    assert (p/'host.mem').read_bytes()==(n/'host.mem').read_bytes()
    assert (n/'rtl/samples.txt').read_bytes()==(n/'func/samples.txt').read_bytes()
    rtl=[v.split() for v in (n/'rtl/samples.txt').read_text().splitlines()[:2*(first+1)]]
    assert rtl[-1][-4:]==(['1','0','1','01f0'] if O else ['0','1','1','01f0'])
    expected=[v.strip() for v in (n/'input.mem').read_text().splitlines()]
    assert len(expected)==7680
    for k,j in [(3,launch[0]),(0,run)]:
        assert host[j-1536:j]==[['1','0','1','1',f'{i:03x}',expected[1536*k+i],('10000')] for i in range(1536)]
    assert sum(a[2]=='1' for a in host[:first])==3072
    with gzip.open(H/'data'/tag/'capture.txt.gz','rt') as fd:
        ref=[next(fd).split() for _ in range(first+1)]
        if O:
            ix=int(next(x['tick0'] for x in table(H/'report/events.csv') if x['point']==tag and x['case']=='miss_start' and x['action']=='lock'))
            same=int(next(x['tick0'] for x in table(H/'report/events.csv') if x['point']==tag and x['case']=='held_start' and x['action']=='complete' and x['address']=='1536'))
            raw=ref[-1]
            assert first<same<ix
            for j in range(first+1,ix+1):
                prev,raw=raw,next(fd).split()
                if j==same:
                    assert raw[2:6]==['1010','600','0000','40000'] and raw[10]=='40000'
                    assert raw[6]==raw[11]=='1ff' and raw[14]=='011' and prev[14]=='101'
                    witnesses.append(dict(point=tag,archive='host_review/held_start',tick0=j,address=raw[3],busy_done_ready='100',
                           wr=1,after_done=1,after_fault=1))
            assert raw[0]==str(ix) and raw[5]==raw[10]=='40000' and raw[3]=='7ff'
            assert raw[6]==raw[11]=='1ff' and raw[14]=='011' and prev[14]=='100'
            witnesses.append(dict(point=tag,archive='host_review/miss_start',tick0=ix,address=raw[3],busy_done_ready='100',
                           wr=1,after_done=1,after_fault=1))
    def idx(name):return taps.index(name)
    def bits(name,n):return [idx(f'{name}_reg[{j}]/Q') for j in reversed(range(n))]
    def join(s,ii):return ''.join(s[k] for k in ii)
    fields={'head':bits('dut/head',6),'reads':bits('dut/core/reads',8),
            'returned':bits('dut/core/returned',8) if C==323 else [],
            'bus':[idx('dut/sram_en[7]_INST_0/O'),idx('dut/sram_wr_mode_INST_0/O')],
            'valid':bits('dut/valid',64),'pins':[idx(k) for k in ['dut/active_reg/Q','dut/complete_reg/Q','host_ready_INST_0/O']],
            'bank':[idx(q) for i in range(8) for q in m['bank'][f'banks[{i}]']]}
    if O:
        fields.update(pkt=bits('pkt',6),cursor=bits('cursor',9),pending=[idx('pending_reg/Q')],fault=[idx('fault_reg/Q')],
                      read_addr=[idx('host_ready_INST_0_i_2/CO[3]')],readable=[idx('host_ready_INST_0_i_3/O')],
                      all_pkt_bits=[idx('host_ready_INST_0_i_10/O')])
    for variant in ('base','slow_max','fast_min'):
        d=p/variant; native=n/('func' if variant=='base' else variant)
        result=json.loads((native/'result.json').read_text())
        assert result['dcp_sha256']==dcp and result['status']==('PASS' if variant=='base' else 'FAIL')
        assert (d/'trace.sv').read_bytes()==(p/'trace.sv').read_bytes()
        cmd=(d/'commands.txt').read_text()
        assert re.findall('# exit=(\\d+)',cmd)==['0']*4
        if variant!='base':
            assert '-transport_int_delays -pulse_int_r 0 -pulse_r 0' in cmd
            assert ('-sdfmax ' if variant=='slow_max' else '-sdfmin ') in cmd
        log=(d/'simulate.log').read_text()
        assert log.count('TRACE_END')==1 and f'TRACE_END count={first+1}' in log
        controls=[v.split() for v in (d/'samples.txt').read_text().splitlines()]
        whole=[v.split() for v in (native/'samples.txt').read_text().splitlines()]
        samp=(d/'state.txt').read_text().splitlines()
        assert len(samp)==len(controls)==len(rtl)
        assert whole[len(controls)-1][6]=='600' and whole[len(controls)-1][-1]==('01f0' if variant=='base' else '0000')
        if variant=='base':assert whole[:len(rtl)]==rtl
        else:
            assert len(whole)==len(rtl) and whole[:-2]==rtl[:-2]
            assert result['words']==0 and all(r[-4:]==['1','0','0','0000'] for r in whole[-2:])
            assert any(f'Fatal: Boundary tick={first} ' in x for x in result['negative_lines'])
        obs=[];comb=collections.Counter();diff={};writes=[];commits=0;active=0
        for j in range(first+1):
            s=samp[2*j]
            assert s==samp[2*j+1] and len(s)==len(taps)
            row=ref[j]
            assert row[2]==''.join(host[j][:4]) and row[3:5]==host[j][4:6]
            assert row[5]==row[10]==host[j][6]
            got={k:join(s,a) for k,a in fields.items()}
            for ph in (0,1):
                t=2*j+ph
                assert controls[t]==whole[t][:11]
                assert controls[t][:8]==['BE'[ph],str(436000+j*12000+ph*2000),*host[j][:6]]
                assert ''.join(controls[t][-3:])==got['pins']
                assert int(''.join(rtl[t][-4:-1]),2)==int(row[5],16)>>16 and rtl[t][-1]==row[5][1:]
            if j<first:assert got['pins'][1]=='0'
            if O:assert got['cursor']=='0'*9 and got['pending']==got['fault']=='0'
            if variant!='base' or j<run:
                assert got['head']=='000000' and got['bus'][1]=='0'
                if O:assert got['pkt']=='000000'
            if j<run:continue
            rel=j-run+1
            obs.append(got);comb[got['bus']]+=1
            if got['bus']=='11':writes.append(rel)
            if variant=='base':
                assert got['bus']=={'000':'00','0ff':'10','1ff':'11'}[row[6]]
                assert got['head']==format(commits%64,'06b')
                if O:assert got['pkt']==got['head']
                commits+=int(got['bus']=='11')
            else:
                base=base_states[rel-1]
                for k in ('reads','returned','bus','bank','valid','head','pins'):
                    if k=='bank' and (base['bus']!='10' or got['bus']!='10'):continue
                    if k not in diff and got[k]!=base[k]:
                        diff[k]=j
                        changes.append(dict(point=tag,variant=variant,group=k,tick0=j,cycle=rel,
                                       expected=base[k],actual=got[k]))
            # Independently reconstruct physical row WADR[6:0], LSB first, from
            # eight logical word addresses recorded in the separate RTL run.
            if row[6]=='0ff' and got['bus']=='10':
                active+=1
                a=int(row[7],16)
                lane=[(a>>(11*k))&2047 for k in range(8)]
                row7=[((v>>3) if v&1024 else ((v>>8)<<5)|(v&31))&127 for v in lane]
                want=''.join(format(v,'07b')[::-1] for v in row7)
                assert (got['bank']!=want)==(variant!='base' and base['bank']!=got['bank'])
        if variant=='base':
            base_states=obs
            assert (comb['10'],comb['11'])==(192,64) and writes[-1]==C and writes[0]==(194 if C==307 else 197)
            if O:assert got['head']=='111111' and got['bus']=='11'
        else:
            assert not writes and got['pins']=='100' and diff['pins']==first
            assert 'reads' in diff or 'returned' in diff
            assert set(comb)<={'00','10','x0'}
        if O:assert got['read_addr']=='1' and got['readable']==got['all_pkt_bits']==got['bus'][1]==got['pins'][2]
        endrows.append(dict(point=tag,variant=variant,aligned=len(samp),tick0=first,core_cycle=first-run+1,
             seen=got['pins'],expect=''.join(rtl[-1][-4:-1]),addr=whole[len(controls)-1][6],data=whole[len(controls)-1][-1],
             read=comb['10'],write=comb['11'],x0=comb['x0'],idle=comb['00'],matched_read_controls=active,
             reads_first=diff.get('reads'),returned_first=diff.get('returned'),bank_first=diff.get('bank'),
             enable_or_wr_first=diff.get('bus'),first_expected_write=base_states.index(next(x for x in base_states if x['bus']=='11'))+run,
             wr=got['bus'][1],head=got['head'],**{k:got.get(k) for k in ('pkt','pending','cursor','fault','read_addr','readable')}))
        print(tag,variant,'aligned',len(samp),comb,diff,flush=True)
    if tag in ('guard307_orig_12','guard6_overlap_12'):
        for v in ('skip_abort','slow_counters','slow_core'):
            folder=p/v
            assert extract_taps(folder/'trace.sv')==taps
            rows=[x.split() for x in (folder/'samples.txt').read_text().splitlines()]
            changed=[i for i,(x,y) in enumerate(zip(host,[line.split() for line in (folder/'host.mem').read_text().splitlines()],strict=True)) if x!=y]
            assert changed==([1541] if v=='skip_abort' else [])
            states=(folder/'state.txt').read_text().splitlines()
            assert len(states)==len(rows)==len(rtl)
            ctr=collections.Counter();first_count=None
            for j in range(first+1):
                s=states[j*2]
                assert s==states[j*2+1] and len(s)==len(taps)
                x,y=rows[2*j:2*j+2]
                assert x[2:]==y[2:] and x[0]+y[0]=='BE' and int(x[1])+2000==int(y[1])==438000+12000*j
                inp=host[j][:6]
                if j==1541 and v=='skip_abort':inp[1]='0'
                assert x[2:8]==inp
                h=join(s,fields['pins'])
                assert h==''.join(x[-3:])
                if O:assert join(s,fields['fault'])=='0'
                if j>=run:
                    ctr[join(s,fields['bus'])]+=1
                    if first_count is None and any(join(s,fields[k])!=base_states[j-run][k] for k in ('reads','returned')):first_count=j
            warn=(folder/'simulate.log').read_text().count('Timing violation in scope')
            assert warn==2*int(O and v=='slow_core')
            if v!='slow_core':
                assert h=='100' and ctr['11']==0
                if v=='slow_counters':assert ctr['10']==192 and first_count is None
            else:
                assert ctr['11']==64 and h==('10x' if O else '011')
            contrast.append(dict(point=tag,variant=v,changed_host_tick0=' '.join(map(str,changed)),first_counter=first_count,
                        read=ctr['10'],write=ctr['11'],host=h,wr=join(s,fields['bus'])[1],head=join(s,fields['head']),
                        fault=join(s,fields['fault']) if O else None,readable=join(s,fields['readable']) if O else None,warnings=warn))
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions disabled')
    assert re.fullmatch('[a-zA-Z0-9_-]+',sys.argv[1])
    dest=HERE/sys.argv[1];dest.mkdir()
    print('archives',check_manifest(H/'host.sha256','a429b57d8b9360de8fb308781be9baf2376e6788f054c567720d13eb6c112941'),
                check_manifest(D/'archive.sha256','30a1180a33413dfc4903fd9aa55304620476fa4ba281f69b054e37ebe5eeee1b'),flush=True)
    endrows=[];structs=[];changes=[];witnesses=[];contrast=[]
    for core in ('guard307','guard6'):
        for kind in ('orig','overlap'):scan(core+'_'+kind+'_12')
    assert sum(r['aligned'] for r in endrows if r['variant']!='base')==56536
    # Compare to published summaries only after reconstructing facts from the sources.
    claimed={(r['point'],r['variant']):r for r in table(D/'final/cases.csv')}
    for x in endrows:
        y=claimed[x['point'],x['variant']]
        for field,target in [('read','reads'),('write','writes'),('aligned','rows'),('seen','host'),('expect','expected_host'),
            ('reads_first','first_read_0'),('returned_first','first_returned_0'),('enable_or_wr_first','first_bus_0'),
            ('bank_first','first_bank_0'),('head','final_head'),('wr','ending_wr'),('pkt','final_pkt'),('cursor','final_cursor')]:
            assert (str(x[field]) if x[field] is not None else '')==y[target],(x['point'],x['variant'],field)
    for x in contrast:
        y=claimed[x['point'],x['variant']]
        assert (x['read'],x['write'],x['host'],x['warnings'])==(int(y['reads']),int(y['writes']),y['host'],int(y['warnings']))
    for name,rows in [('points',endrows),('closure',structs),('first',changes),('late_control',witnesses),('contrast',contrast)]:
        out(name+'.csv',rows)
    print('PASS original assertions checked on archived samples only')
