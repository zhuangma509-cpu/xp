"""Read-only checks of archived experiments. Successful checks reproduce failures. They do not release a DCP."""
from incident import *
import cone,shlex,hashlib
from collections import Counter
def table(name):
    with (P/name).open() as f:return list(csv.DictReader(f))
def data(name):return json.loads((P/name).read_text())
def txt(name):return (P/name).read_text()
def recompute():
    assert __debug__
    assert len(table('incident/identity.csv'))==13 and all(k['same']=='True' for k in table('incident/identity.csv'))
    verify_hash={}
    full=P/'internal/slow-paired'
    for file in ('bus.txt','pipeline.txt','output.mem','samples.txt','events.txt'):
        verify_hash[file]=digest(full/file)
        assert verify_hash[file]==digest(T/file)
    assert all(i==648 for i in data('incident/counts.json').values())
    err=table('incident/truth_errors.csv')
    assert len(err)==3 and { (int(a['cycle']),int(a['lane'])) for a in err if a['tag']=='last2'}==set(cases)
    # Delayed inputs, feedback and computed XOR observed separately from delivered O.
    probes=defaultdict(list);direct=defaultdict(list)
    for row in (full/'inside.txt').open():
        t,l,k,*v=row.split()
        if k in ('last2','@last2'):probes[int(l),k].append((int(t),*v))
    for row in (P/'wave/packed/paired/sim.log').open():
        if row.startswith('INSIDE '):
            _,l,t,*v=row.split();direct[int(l)].append((int(t),*v))
    mismatch={};samples=0
    for l in range(4):
        for t,*v in probes[l,'@last2']:
            if edge(162)<=t<=edge(323):
                samples+=1
                assert v[:4]==v[4:8]
                assert v[8]==v[-1][-3:]+str(int(v[0])|int(v[1]))
                expected=f'{int(v[7],2)^int(v[8],2):04b}'
                assert carry(v)==(expected,v[10])
                if expected[-2:]!=v[9][-2:]:
                    c=(t-edge(0))//14000
                    mismatch[c,l]=dict(clock_ps=t,CI=v[0],DI=v[2],S=v[3],CI_in=v[4],DI_in=v[6],S_in=v[7],CO_fb=v[8],xor=expected,observed_O=v[9],CO=v[10])
    assert samples==648 and set(mismatch)==set(cases)
    # Distinguish event interleaving inside one picosecond from per-net edges.
    differences=table('incident/payload/differences.csv')
    pipes=[readpipe(d) for d in [G/'rtl',T]]
    for c,l in cases:
        r=[(t,*[v[i] for i in (0,2,3,4,6,7,8,9,10)]) for t,*v in probes[l,'last2'] if edge(c-1)<t<edge(c)]
        m=[row for row in direct[l] if edge(c-1)<row[0]<edge(c)]
        assert all(compress(r,[j])==compress(m,[j]) for j in range(1,10))
        assert dict((t,v) for t,*v in r)==dict((t,v) for t,*v in m)
        z=mismatch[c,l];last=compress(r,[8])[-1][0]
        z.update(full_rows=len(r),mini_rows=len(m),same_pin_edges=True,last_O_ps=last,O_stable_ps=edge(c)-last)
        diff=next(a for a in differences if int(a['lane'])%4==l)
        assert int(diff['row'])*4+int(diff['column'])//8==int(diff['group'])
        idx=int(diff['row'])*32+int(diff['column']);element=int(diff['lane']);offer=int(diff['producer'])
        for n,(folder,key) in enumerate([(G/'rtl','expected'),(T,'actual')]):
            word=diff[key]
            assert pipes[n][f'm{l}',c+3][-1]==word
            q=pipes[n]['q',offer]
            assert q[0]=='1' and int(q[1],16)==int(diff['group'])
            assert (int(q[4],16)>>(16*element))&65535==int(word,16)
            bus=(folder/'bus.txt').read_text().splitlines()[int(diff['bus_index'])].split()
            assert bus[:5]==['0','0',diff['edge'],'1','ff'] and bus[-1]==q[4]
            assert (folder/'output.mem').read_text().splitlines()[idx].lower()==word
        z.update(y_cycle=c+3,offer=offer,write=int(diff['edge']),row=int(diff['row']),column=int(diff['column']),expected=diff['expected'],actual=diff['actual'])
    cnt=table('incident/capture.csv')
    timing=dict(samples=len(cnt),min_pre_ps=min(float(r['before_minus_setup_ps']) for r in cnt),min_post_ps=min(float(r['after_minus_hold_ps']) for r in cnt))
    assert timing==dict(samples=69,min_pre_ps=7284,min_post_ps=1509)
    payload=data('incident/payload/details.json')
    assert payload['different_control_or_address']==payload['different_read_payload']==0
    assert payload['write_errors']==payload['readback_errors']==3 and payload['readback_equals_writes']
    links=table('incident/links.csv')
    assert len(links)==12 and all((p['edges_match_rounded']=='1')==(p['input']=='CI') for p in links)
    return dict(repeated_hashes=verify_hash,stable_pin_samples=samples,inside={f'{c}.{l}':mismatch[c,l] for c,l in cases},D_checks=timing,links_matching=3,links_total=12)
def counterexamples():
    checks=table('matrix/summary.csv')
    assert len(checks)==66
    for r in checks:
        shape,mode=r['DI_S_O_switches'].split('_')
        if r['window']=='spaced':
            assert r['ideal']==r['replay']
            continue
        assert r['all_input_edges_same']=='1'
        if mode=='paired' or shape=='111' and mode=='ug900':
            if shape[-1]=='1':
                assert r['replay']==r['full']!=r['ideal'] and r['all_O_CO_edges_same']=='1'
            else:assert r['replay']==r['ideal']
        if mode=='two':assert r['replay']==r['ideal']
    assert data('wave/packed/samplecheck.json')['diff']==[]
    arcs={}
    rows=table('calibration/arcs.csv')
    for mode in sorted(set(r['mode'] for r in rows)):
        group=[r for r in rows if r['mode']==mode]
        count={tag:sum(int(r[tag]) for r in group) for tag in ['arc_match','max_match','final_match']}
        assert len(group)==36 and count['arc_match']==18 and count['final_match']==36
        assert Counter(r['input_edge'] for r in group)=={'rise':18,'fall':18}
        if '_normal_' in mode:assert count['max_match']==36
        if '_reverse_' in mode:assert count['max_match']==6
        arcs[mode]=count
    grids=data('minimal_run/summary.json')
    assert [v['split_bad'] for v in grids]==[2080,2080,300,2080,1176,0,2080,0,2080,2080]
    for g in grids[:2]:
        assert g['prediction_diff']==g['split_x']==g['wrong_init']==0
        assert [g[f'bad_at{j}'] for j in (65,66,67)]==[64,0,0]
    assert grids[0]['whole_bad']==0 and grids[1]['whole_bad']==grids[1]['whole_x']==4900
    five=data('five_check/summary.json')
    assert len(five)==5 and [v['split_bad'] for v in five]==[3341,3341,8461,703,3341]
    assert all(v['prediction_diff']==v['split_x']==v['wrong_init']==0 for v in five)
    native=data('native_check/results.json')
    assert len(native)==12 and all(v['prediction_diff']==v['x']==0 for v in native)
    side=[v for v in native if v['order']=='normal' and v['field']=='max']
    assert len(side)==6 and all(v['plain_diff']==0 for v in side)
    startup=table('early/summary.csv')
    for r in startup:
        assert int(r['n_bad_gaps'])=={'UG900':49,'limit40':39,'limit20':19}.get(r['edit'],0)
    cone_tests=table('startup/summary.csv')
    assert len(cone_tests)==8 and sum(int(r['diffs'])==0 for r in cone_tests)==2
    for r in cone_tests:
        if r['edit']=='closed':assert r['identical_samples']==r['identical_events']=='True'
        if r['edit']=='all':assert int(r['boundaries'])==656 and int(r['diffs'])==0
    return dict(factorial_rows=len(checks),measured_arcs=arcs,native_grid=native,early_X=zero_nonempty(startup))
def zero_nonempty(rows):
    assert rows
    return [dict(corner=r['corner'],pulse_edit=r['edit'],gaps=r['wrong_gaps_ps']) for r in rows if r['wrong_gaps_ps']]
def gates(which):
    allr={}
    for candidate in which:
        gate=P/candidate
        rows=data(gate/'summary.json')
        for r in rows:
            mode=r['mode']
            if mode in ('rtl','func','fast'):
                assert r['status']==('SAMPLES_PASS_ONLY' if mode=='fast' else 'PASS')
                assert (r['completed'],r['aborted'],r['beats'],r['words'])==(4,1,1150,2048)
                words=bytes.fromhex((gate/'expected.mem').read_text())
                assert bytes.fromhex((gate/mode/'output.mem').read_text())==words
                assert r['output_sha256']==hashlib.sha256(words).hexdigest()
        if candidate not in ('gate304','gate307'):continue
        assert len(rows)==4
        root=P/('address'+candidate[-3:]);ann=data(gate/'annotations.json')
        for side in ['slow','fast']:
            mode=side+'-extra';trial=gate/mode;key=candidate+'/'+mode
            cmd=shlex.split(next(z for z in (trial/'commands.txt').read_text().splitlines() if ' xelab ' in z))
            assert ('-sdfmax' if side=='slow' else '-sdfmin') in cmd
            assert '-transport_int_delays' in cmd and '-pulse_e' not in cmd
            for k in ('-pulse_r','-pulse_int_r'):assert cmd[cmd.index(k)+1]=='0'
            r=data(trial/'result.json')
            assert r['status']=='FAIL' and r['sdf_syntax']=='OPEN_EOF' and r['runtime_coverage']=='UNPROVEN'
            assert ann[side]['unclosed']==3 and ann[side]['netlist_mismatch']==0 and r['annotations']==1
            final=(trial/'samples.txt').read_text().splitlines()[-1].lower().split()
            pred=data(root/'predictions'/mode/'prediction.json')
            comp=cone.compare(root/'trace'/mode,trial)
            assert pred['first_different']==final[:9] and comp['matched']==comp['full_snapshots']==13
            assert pred['first_fault_cycle']==2 and 'x' in final[8] and final[7]=='ff'
            allr[key]=dict(final_B=final[:9],edge_ps=pred['edge_ps'],cone_unknown_bits=pred['unknown_positions'],cone_compare=comp)
    return allr
if __name__=='__main__':
    assert __debug__
    out=P/sys.argv[1];out.mkdir()
    print(datetime.datetime.now(),sys.argv,flush=True)
    result=dict(qualification=False,diagnostic=recompute(),micro=counterexamples())
    targets=['g6fast','rapid','gate304']+([] if '--pending307' in sys.argv else ['gate307'])
    result['gates']=gates(targets)
    result['reviewed']=targets
    (out/'checks.json').write_text(json.dumps(result,indent=2)+'\n')
    stamp(out,[Path(__file__),P/'incident.py',HERE/'cone.py',out/'checks.json'])
    print(datetime.datetime.now(),'reproduced documented failures',flush=True)
