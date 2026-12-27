"""Compare like-for-like OOC reports. A failing stage remains visible, including negative WNS."""
import argparse
import csv
from hashlib import sha256
import os
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
BASE=ROOT/'work/nz/fa_signoff/research/package_test/final1/ooc'
SOURCE=HERE.parent/'softmax/rtl2'
STAGES=('synth','opt','place','route','physopt','reopen')
USED=set()


def payload(p):
    USED.add(p)
    return p.read_text(errors='replace')


def save(p,rows):
    with p.open('x',newline='') as f:
        out=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def timing(f):
    lines=payload(f).splitlines()
    idx=next(i for i,x in enumerate(lines) if x.strip().startswith('WNS(ns)'))
    labels='wns tns setup_bad setup_total whs ths hold_bad hold_total wpws tpws pulse_bad pulse_total'.split()
    return dict(zip(labels,lines[idx+2].split(),strict=True))


def report_hierarchy(folder):
    data=payload(folder/'route_util_hier.rpt')
    assert 'Vivado v.2025.2 (lin64) Build 6299465' in data and 'xc7a35tcpg236-1' in data
    cells={}
    for s in data.splitlines():
        col=[k.strip() for k in s.split('|')[1:-1]]
        if len(col)==10 and col[2].isdigit():
            cells[col[0]]=dict(zip(('lut','logic','lutram','srl','ff','ramb36','ramb18','dsp'),
                                  map(int,col[2:]),strict=True))
    return cells


def critical(f,kind):
    raw=payload(f)
    return {kind+'_'+x:re.search(r'(?m)^\s*'+key+r':\s*(\S+)',raw)[1]
            for x,key in [('src','Source'),('dst','Destination')]}


def route(f):
    s=payload(f)
    def count(label):
        return int(re.search(label+r'\.+\s*:\s*(\d+)',s)[1])
    assert count('routable nets')==count('fully routed nets') and count('nets with routing errors')==0
    return count('fully routed nets')


def check(f):
    counts=re.findall(r'checking (\w+) \((\d+)\)',payload(f))
    assert len(dict(counts))>=12 and all(int(x)==0 for _,x in counts)
    return len(dict(counts))


def audit(folder,tag,n):
    phases=[]
    for stage in STAGES:
        where=folder/stage
        cells=report_hierarchy(where)
        core=cells['flash_attention_top']
        lanes=[v for k,v in cells.items() if re.fullmatch(r'g_lane\[\d+\]\.u_lane',k)]
        assert len(lanes)==n and cells['array']['dsp']==64
        assert core['logic']+core['lutram']+core['srl']==core['lut']
        values=timing(where/'route_timing.rpt')
        phases.append(dict(design=tag,phase=stage,**core,
                           sm_lut=cells['sm']['lut'],sm_ff=cells['sm']['ff'],
                           exp_lut=sum(r['lut'] for r in lanes),exp_ff=sum(r['ff'] for r in lanes),
                           **values,**critical(where/'route_paths_max.rpt','max'),
                           **critical(where/'route_paths_min.rpt','min'),
                           routed=route(where/'route_status.rpt') if stage in STAGES[3:] else ''))
    cl=payload(folder/'p14/active.xdc')
    for command in ('create_clock -period 14.000 -name clk [get_ports clk]',
                    'set _xlnx_shared_i0 [get_ports -filter {DIRECTION == IN && NAME != clk}]',
                    'set _xlnx_shared_i1 [all_outputs]','set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]'):
        assert command in cl
    for ix,direction in enumerate(['input','output']):
        for key in ['min','max']:
            assert f'set_{direction}_delay -clock clk -{key} 2.000 $_xlnx_shared_i{ix}' in cl
    assert 'No valid timing exceptions found' in payload(folder/'reopen/route_exceptions.rpt')
    assert not re.search(r'(?m)^\s*set_(false_path|multicycle_path|clock_groups|disable_timing)',cl)
    check0=check(folder/'reopen/route_check.rpt')
    check1=check(folder/'p14/checks.rpt')
    extended=timing(folder/'p14/extended.rpt')
    assert extended==timing(folder/'p14/original.rpt')
    assert all(phases[-1][k]==val for k,val in extended.items())
    assert all(phases[-1][k]==phases[-2][k] for k in extended)
    # 主动读完扩展 DRC、方法学告警与 DSP 路径，不依赖封装检查器提前返回。
    warnings=[]
    for f in ('expanded_drc.rpt','methodology.rpt'):
        rows=payload(folder/'reopen'/f)
        count=int(re.search(r'Checks found:\s*(\d+)',rows)[1])
        lines=[]
        for s in rows.splitlines():
            col=[x.strip() for x in s.split('|')[1:-1]]
            if len(col)==4 and col[-1].isdigit():
                lines.append(dict(design=tag,report=f,rule=col[0],severity=col[1],
                                  message=col[2],count=int(col[-1])))
        assert sum(r['count'] for r in lines)==count and all(r['severity'] in ('Warning','Advisory') for r in lines)
        warnings+=lines
    assert len(payload(folder/'cascade.tsv').splitlines())==1
    rows=list(csv.DictReader(payload(folder/'direct.tsv').splitlines(),delimiter='\t'))
    assert len({r['name'] for r in rows})==64
    assert len({(r['name'],r['bus'],r['bit']) for r in rows})==len(rows)==3072
    active=[]
    for r in rows:
        assert r['a_input']==r['b_input']=='DIRECT'
        if int(r['bit'])>=16:
            assert r['net_type']=='GROUND'
        else:
            for side in ('min','max'):
                assert r[side+'_end']==f"{r['name']}/{r['bus']}[{r['bit']}]"
            active.append(r)
    assert len(active)==2048
    log=payload(folder/'vivado.log')
    assert 'PRE_OR_CLR_PINS=0' in log and '\nCOMPLETE reports only.' in log
    assert 'EXP_MODE=1' in log and '-flatten_hierarchy none' in log
    summary=dict(design=tag,**extended,check_classes=check0,extended_classes=check1,
                 routed=phases[-1]['routed'],active_dsp_in=len(active),
                 min_dsp_input_slack=min(float(r['min_slack']) for r in active),
                 max_dsp_input_worst_slack=min(float(r['max_slack']) for r in active),
                 sdf_zero_delay_log_lines=sum('Zero Delays will be used for arc' in x for x in log.splitlines()),
                 result_sha256=sha(folder/'result.dcp'))
    USED.add(folder/'result.dcp')
    return phases,warnings,summary


def main(candidate,out):
    if not __debug__:
        raise RuntimeError('请勿用 -O')
    out.mkdir(exist_ok=False,parents=True)
    for line in payload(candidate/'input.sha256').splitlines():
        digest,name=line.split('  ',1)
        assert digest==sha(SOURCE/name),name
        USED.add(SOURCE/name)
    assert sha(SOURCE/'rtl/opt_sm.v')=='0de39885d36d3086747fb509ab2c52774c9b6d877690b3cdd12e0ff61ce57cf4'
    confirmed=False
    for line in payload(candidate/'exports.sha256').splitlines():
        digest,name=line.split('  ',1)
        if name=='result.dcp':
            assert digest==sha(candidate/name)
            confirmed=True
    assert confirmed
    before,w0,a0=audit(BASE,'sync350',8)
    after,w1,a1=audit(candidate,'exp2',2)
    save(out/'phases.csv',before+after)
    save(out/'warnings.csv',w0+w1)
    save(out/'coverage.csv',[a0,a1])
    delta=[]
    for k in ('lut','logic','lutram','srl','ff','ramb36','ramb18','dsp','sm_lut','sm_ff','exp_lut','exp_ff'):
        a,b=before[-1][k],after[-1][k]
        delta.append(dict(metric=k,base=a,narrow=b,change=b-a,change_pct=100*(b-a)/a if a else ''))
    save(out/'delta.csv',delta)
    USED.update([HERE/'compare.py',HERE/'implement.sh'])
    with (out/'sources.sha256').open('x') as f:
        for file in sorted(USED):
            print(sha(file),os.path.relpath(file,ROOT),file=f,sep='  ')
    ok=all(float(a1[k])>=0 for k in ('wns','whs','wpws','min_dsp_input_slack','max_dsp_input_worst_slack'))
    print(f"Compared 6 phases, 2 designs. Reopened OOC timing {'PASS' if ok else 'FAIL'}, WNS={a1['wns']} WHS={a1['whs']}.")
    print('Review warnings.csv. No gate simulation or board verification.')
    if not ok:
        raise SystemExit(1)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--candidate',type=Path,default=HERE/'rtl2')
    ap.add_argument('--out',required=True,type=Path)
    args=ap.parse_args()
    main(args.candidate.resolve(),args.out)
