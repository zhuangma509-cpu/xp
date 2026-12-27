"""Rebuild tables and key assertions from logs. Does not run simulation, edit historical data or require a fresh Vivado invocation."""
from origins import *
from rescope import k,records
import shlex
top=A/'onset'
modes=['slow_max','fast_min','fast_max','slow_min']
class Audit:
    def __init__(self,d):self.path=d;d.mkdir();self.summary={};self.sources=set()
    def load(self,f):
        self.sources.add(f);return f.read_text()
    def json(self,f):return json.loads(self.load(f))
    def table(self,f):return [l.lower().split() for l in self.load(f).splitlines() if l]
    def hist(self,f,cut=None):self.sources.add(f);return history(f,cut)
    def csv(self,name,head,data):
        with (self.path/(name+'.csv')).open('x') as dest:
            w=csv.writer(dest,lineterminator='\n')
            w.writerow(head.split());w.writerows(data)
    def proof(self):
        checkhash(N/'libraries.sha256')
        e=self.json(native/'export.json')
        dcp=N.parent/'physical/runs/r1'/tag/'final.dcp'
        self.sources.add(dcp)
        assert e['dcp_sha256']==digest(dcp)=='c67e8908274fcaddaee6ec80c5584efdedc833c69e82e65e2677526d66675aa3'
        for p,model in [(11500,native/'models'),(12000,T/'export307/models')]:
            tr=top/str(p)/'trace'
            for corner in ['slow','fast']:
                f=src_sdf(corner)
                raw=self.load(model/f);sub=self.load(tr/f)
                assert sub.count('(')-sub.count(')')==3 and sub.count('(PATHPULSE (50.0))')==739
                _,orig=records(raw);_,small=records(sub)
                assert len(small)==1105 and small[''].count('(INTERCONNECT ')==4320
                assert all(orig[id]==chunk for id,chunk in small.items() if id)
                assert set(small[''].splitlines())<=set(orig[''].splitlines())
                if p==11500:assert digest(model/f)==e['models'][f]
            self.sources.add(model/'post_time.v')
            assert self.load(tr/'diag.sdf')==self.load(tr/'post_time.sdf').replace('(PATHPULSE (50.0))','')+'\n)\n)\n)\n'
        self.summary['inputs']=dict(r1_dcp=e['dcp_sha256'],r1_net=e['models']['post_time.v'],retained_leaf=1104,retained_internal_links=4320,
                                    pathpulse=739,open_eof=3)
    def startup(self):
        table=[];rootdata=[];nstd=0
        for p in [11500,12000]:
            d=top/str(p);drv=driver(p)
            for mode in (modes if p==11500 else modes[:2]):
                side,field=mode.split('_')
                full=fixture/mode if p==11500 else T/'gate307'/(side+'-extra')
                if p==11500:
                    e=self.json(full/'result.json')
                    assert e['status']=='FAIL' and e['annotations']==1 and e['negative_lines']==['Fatal: bad address or enable']
                    assert e['dcp_sha256']==self.summary['inputs']['r1_dcp'] and e['sdf_field']==field
                    assert e['bus_beats']==1 and e['first_bus_difference']['got'][2]=='2'
                    assert 'Time: 495750 ps' in self.load(full/'simulate.log')
                    assert e['sdf_sha256']==digest(native/'models'/src_sdf(side))
                    assert ' -transport_int_delays -pulse_int_r 0 -pulse_r 0 -s test' in self.load(full/'commands.txt')
                commands=self.load(d/mode/'commands.txt')
                assert ' -transport_int_delays -pulse_int_r 0 -pulse_r 0 -s test' in commands
                assert ' -sdf'+field+' ' in commands and commands.count('-sdf')==1
                std=None
                for sty in ['BASE','RESET','IDLE']:
                    nstd+=1
                    r=analyze(d,p,mode,drv,sty)
                    frozen=self.json(top/'analysis'/f'{p}_{mode}_{sty}.json')
                    assert frozen==json.loads(json.dumps(r))
                    for f in ['samples.txt','control.txt','events.txt']:self.sources.add(d/mode/sty/f)
                    assert r['q_k_v_out_at_ps'][1000]==[0]*4
                    assert r['q_k_v_out_at_ps'][r['accepted']+1000]==[0,512,1024,1536]
                    assert r['last_addr_transition_ps']<10000
                    if sty=='BASE':
                        a=self.table(full/'samples.txt');b=self.table(d/mode/sty/'samples.txt')
                        assert len(a)==(14 if p==11500 else 13)
                        assert [r[:9] for r in a]==[r[:9] for r in b[:len(a)]]
                        std=r
                        for n,info in r['roots'].items():
                            if info['kind']=='CARRY4':
                                assert info['O_truth']!=info['O'] and 'x' in info['O']
                            else:
                                assert n=='core/addr[11]_INST_0_i_3' and info['kind']=='LUT3' and info['pin_history']['O']==[(0,'x')]
                            rootdata.append([p,mode,n,info['kind'],info['inputs_settled_ps'],info.get('CI'),info.get('DI'),info.get('S'),info.get('O','x'),
                                             info.get('O_truth','0'),' '.join(map(str,info['addr_bits']))])
                    else:
                        for key in ['roots','addr_histories','unknown_addr_bits','last_addr_transition_ps','root_known_to_X']:
                            assert std[key]==r[key]
                        assert std['B'][2:]==r['B'][2:] and std['E'][2:]==r['E'][2:]
                    first=lambda key:r[key][0][0] if r[key] else None
                    table.append([p,mode,sty,r.get('matched_full'),r['rst'][-1][0],r['start'][-2][0],r['accepted'],r['B'][1],r['E'][1],
                                   first('first_known_to_X'),first('root_known_to_X'),first('first_addr_known_to_X'),r['last_addr_transition_ps'],
                                   len(r['roots']),len(r['unknown_addr_bits']),' '.join(map(str,r['unknown_addr_bits'])),r['B'][8]])
        assert nstd==18
        self.csv('onset','period mode test full_prefix reset start accept B E first_known_X first_root_known_X first_top_known_X last_top_event sources unknown_count unknown_bits active_hex',table)
        self.csv('sites','period mode instance kind inputs_settled_ps CI DI S observed ideal addr_bits',rootdata)
        self.summary['onset']=dict(cases=nstd,native11p5=4,native12=2,variants=12)
    def differential(self):
        data=[];baseline=top/'11500'
        for d in sorted((top/'controls').iterdir()):
            _,side,field,test=d.name.split('_',3);mode=side+'_'+field
            sd=self.load(d/'selective.sdf');orig=self.load(baseline/'trace'/src_sdf(side))
            clean=lambda s:s.replace('(PATHPULSE (50.0))','').replace('(PATHPULSE (0.0))','')
            assert clean(sd)==clean(orig)
            a=self.hist(d/'events.txt',495750);b=self.hist(baseline/mode/'BASE/events.txt',495750)
            assert len(a)==len(b)==6055
            diff=sum(v!=b[n] for n,v in a.items())
            rows=self.table(d/'samples.txt');B,E=rows[12:14]
            assert B[1]=='493750' and E[1]=='495750' and B[2:]==E[2:]
            unknown=[j for j,v in enumerate(E[-1][::-1]) if v=='x']
            r=self.json(d/'result.json')
            assert unknown==r['actual']
            rtl=self.table(fixture/'rtl/samples.txt')
            errors=[x[1] for x,y in zip(rows,rtl) if x[:8]!=y[:8] or x[7]!='00' and x[8]!=y[8]]
            if mode=='slow_max' and test in ['one','all','explicit']:assert diff==0
            if mode=='slow_max' and test in ['omit_all','only_source','only_first','only_last']:assert unknown==[41,43,85,86]
            data.append([mode,test,sd.count('PATHPULSE (50.0)'),sd.count('PATHPULSE (0.0)'),diff,' '.join(map(str,r['predicted'])),
                         ' '.join(map(str,unknown)),r['predicted']==unknown,len(errors),len(rows),errors[0] if errors else ''])
        assert len(data)==12
        self.csv('pulse','mode edit pulse50 pulse0 changed_pin_sequences predicted_X actual_X predicted_mask repeated_errors samples first_wrong_B',data)
        chain=[];count=0
        for mode in modes:
            q=A/'chains2'/mode
            sim=self.load(q/'sim.log')
            h=self.hist(baseline/mode/'BASE/events.txt',495750)
            for tag,summary in self.json(q/'results.json').items():
                assert len(summary)==15 and all(v['equal_inputs'] for v in summary.values())
                dif=[];bad=[];dynamic=0
                for n,v in summary.items():
                    logs=[l.split() for l in sim.splitlines() if l.startswith(f'CHAIN {tag} {n} ')]
                    source={int(l[3]):l[-1] for l in logs}
                    ref={t:vector(h,n+'/O',t,4,']') for t in {tm for j in range(4) for tm,x in h[n+f'/O[{j}]']}}
                    last=lambda table,t:next((table[tt] for tt in sorted(table,reverse=True) if tt<=t),'xxxx')
                    if all(last(source,t)==last(ref,t) for t in set(ref)|set(source)):dynamic+=1
                    line=next(l.split() for l in sim.splitlines() if l.startswith(f'SUM {tag} {n} '))
                    assert line[3:]==v['replayed'] and last(source,110000)==v['replayed'][-1]
                    if not v['equal_out']:dif.append(n)
                    if not v['correct']:bad.append(n+'='+v['replayed'][-1])
                if tag=='shared':assert dynamic==15 and not dif;count+=dynamic
                chain.append([mode,tag,dynamic,15-len(dif),len(bad),' '.join(bad)])
        assert count==60
        self.csv('chains','mode layout equal_O_streams equal_O_final failing_sites failing_outputs',chain)
        lut=self.table(A/'isolated/fast_max/sim.log')
        cases=self.json(A/'isolated/fast_max/prediction.json')
        values={int(l[1]):l[2] for l in lut if l and l[0]=='site'}
        used=[p for p in cases if p['key']=='I2'];assert len(used)==324
        assert all(values[p['id']]==('x' if 0<p['gap']<(p['pp'] or 0) else '0') for p in used)
        order=self.table(A/'order87/sim.log');cols=[l for l in order if l and l[0]=='point']; assert len(cols)==321
        thresholds=[144,144,163,128,144]
        for j,t in enumerate(thresholds):
            assert all(l[2+j]==('00xx' if int(l[1])<t else '0000') for l in cols)
        assert all(l[7]==('000x' if int(l[1])>=282 else '0000') for l in cols)
        self.summary['differential']=dict(shared_vector_streams=count,LUT3=324,CARRY4_order=thresholds,whole_word_fails_from=282)
    def residual(self):
        ref=self.table(T/'gate307/rtl/samples.txt');orig=top/'12000/diag_max/FRAME'
        rows=self.table(orig/'samples.txt');assert len(rows)==628
        prev=self.table(T/'pulse_link/307_slow_all/samples.txt')
        assert rows==prev[:len(rows)]
        h=self.hist(orig/'events.txt')
        eh=self.hist(T/'pulse_link/307_slow_all/events.txt',int(rows[-1][1]))
        end=int(rows[-1][1])
        discrepancies=[n for n,v in h.items() if [(t,x) for t,x in v if 0<t<=end]!=[(t,x) for t,x in eh[n] if 0<t<=end]]
        assert not discrepancies,discrepancies[:2]
        errors=[(x,y) for x,y in zip(rows,ref) if x[:8]!=y[:8] or x[7]!='00' and x[8]!=y[8]]
        assert len(errors)==30
        report=[]
        for i,(x,y) in enumerate(errors):
            j=i//2;dt=96000*j;t=604000+dt+2000*(i%2)
            assert int(x[1])==t and x[7]=='ff' and x[:8]==y[:8]
            assert int(x[8],16)^int(y[8],16)==0x5000
            early=(596738 if j%2==0 else 596749)+dt
            idx=58 if j%2==0 else 64
            assert any(u==early for u,v in h[f'core/addr[{idx}]_INST_0/O'])
            assert [(u,x) for u,x in h[k+'/O[3]'] if 594000+dt<u<604000+dt]==[(early,str(1-j%2)),(596778+dt,str(j%2))]
            report.append([i,x[0],t,x[8],y[8],idx,early,596778+dt])
        self.csv('residual','i phase t_ps observed expected simultaneous_other_bit early_O3 stale_O3',report)
        alt=[];layouts=list(sorted((top/'porttest').iterdir()))
        for d in layouts:
            p,side,field,tag=d.name.split('_')
            readout=self.table(d/'samples.txt'); assert len(readout)==628
            rt=ref if p=='12000' else self.table(fixture/'rtl/samples.txt')
            err=[m for m,n in zip(readout,rt) if m[:8]!=n[:8] or m[7]!='00' and m[8]!=n[8]]
            if p=='12000':
                assert not err
                z=self.hist(d/'events.txt')
                for n in [n for n in h if n.startswith(k+'/') and n.split('/')[-1].startswith(('S[','DI[','CI','CYINIT'))]:
                    if tag!='all':assert h[n]==z[n],n
                assert all((597121+96000*j,str(1-j%2)) in z[k+'/O[3]'] for j in range(15))
            else:assert len(err)==(604 if side=='slow' else 616)
            alt.append([d.name,len(readout),len(err),err[0][1] if err else '',readout[12][8]])
        self.csv('wire_groups','case samples errors first_error_B first_read',alt)
        shifts=[]
        for name,t,ts in [('sibling_11',596749,596778),('sibling_75',596705,596778),('S_17',596738,596795)]:
            d=top/'perturb'/name;z=self.hist(d/'events.txt',606000)
            assert all(z[n]==[(tm,v) for tm,v in h[n] if tm<=606000] for n in h if n.startswith(k+'/') and n.split('/')[-1].startswith(('S[','DI[','CI','CYINIT')))
            assert [[tm,v] for tm,v in z[k+'/O[3]'] if tm>594000]==[[t,'1'],[ts,'0']]
            if name=='sibling_75':assert (596705,'0') in z['core/addr[67]_INST_0/O']
            shifts.append([name,t,ts,vector(z,k+'/O',604000,4,']')])
        self.csv('shifts','case early_O3 stale_O3 O_at_604000',shifts)
        self.summary['residual']=dict(equal_samples=628,unequal_vs_rtl=30,matching_streams_after_zero_ps=len(h),xor=hex(0x5000))
    def minimal(self):
        for folder in ['residual','sibling2','broad2','mini_pair']:
            if folder=='residual':
                rr=self.json(A/folder/'summary.json')
                assert len(rr)==15 and all(r['O']=='1000' for r in rr) and rr[0]['entering_diffs']==[]
            else:
                rr=self.json(A/folder/'results.json')
                if folder=='broad2':
                    assert rr['exact58noload']['O']==rr['exact58noload']['sram']=='0010'
                    assert not rr['exact58noload']['different_toggles']
                    assert rr['flat58']['O']=='1000'
                if folder=='mini_pair':
                    assert not rr['record']['different_toggles']
                    for k0 in ['record','window','five','five_shift','two','three']:assert rr[k0]['O']=='0010'
                    for k0 in ['spare58','flat','no58','five_flat','five_spare','five_late']:assert rr[k0]['O']=='1000'
        cases=[('vendor','pair_sweep'),('logic','mapped/raw'),('reduced','mapped/reduced'),('same_delays','mapped/static'),
               ('icarus_map','mapped/icarus'),('icarus_no_delay','mapped/logic'),('three','focus_bits/three'),('four','focus_bits/paired'),
               ('two','focus_bits/two'),('iverilog_specify','focus_bits/iverilog_specify'),('iverilog_logic','focus_bits/iverilog_logic'),('whole_specify','focus/three')]
        out=[]
        for tag,path in cases:
            sim=self.load(A/path/'sim.log')
            assert 'BAD_RESET' not in sim
            a=[q.split()[1:] for q in sim.splitlines() if q.startswith('POINT ')]
            assert len(a)==2402 and [int(z[0]) for z in a[1:]]==list(range(1400,3801))
            assert all(q[2]=='1000' for q in a)
            if tag=='vendor':ref=a
            if tag in ['logic','reduced']:assert a==ref
            wrong=[int(q[0]) for q in a[1:] if q[1]!='1000']
            if tag in ['vendor','logic','reduced','same_delays','three','four']:
                assert wrong==list(range(2540,2628)) and a[0][1]=='0010'
            else:assert not wrong
            out.append([tag,path,len(wrong),a[0][1],a[0][2],' '.join(map(str,[wrong[0],wrong[-1]])) if wrong else ''])
        self.csv('pairs','case path wrong_2401 raw_grouped raw_whole range',out)
        pred=self.json(A/'projection/frozen_prediction.json');assert len(pred)==6
        checks=[]
        for tag,q in pred.items():
            sim=self.load(A/'projection'/tag/'three/sim.log')
            a=[l.split()[1:] for l in sim.splitlines() if l.startswith('POINT ')][1:]
            assert len(a)==2401 and all(v[2]=='1000' for v in a) and 'BAD_RESET' not in sim
            mismatches=[v for v in a if v[1]!=('0010' if q['lo']<=int(v[0])<=q['hi'] else '1000')]
            assert mismatches==([['2550','0100','1000']] if tag=='shift_arc' else [])
            checks.append([tag,*q['shift'],q['lo'],q['hi'],len(mismatches)])
        self.csv('forecasts','test S3_delta CO_delta aux_delta O_delta predicted_min predicted_max disagreements',checks)
        self.summary['sweep']=dict(positions=2401,wrong=88,flat_wrong=0,synthetic_projection=14406,exceptions=1)
    def census(self):
        manifests=[f for f in sorted(A.rglob('inputs.sha256')) if f.parent!=self.path]
        for f in manifests:checkhash(f)
        timing=0
        for f in A.rglob('elab.log'):
            txt=f.read_text()
            if 'Built simulation snapshot test' in txt:
                assert 'ERROR:' not in txt
                if 'SDF backannotation was successful' in txt:
                    timing+=1;assert txt.count('SDF backannotation was successful')==1
                    assert '-transport_int_delays -pulse_int_r 0 -pulse_r 0' in txt
                for l in txt.splitlines():
                    if l.startswith('WARNING:'):assert '43-3431' in l,(f,l)
        mem=[int(g[1]) for f in A.rglob('*.usage') if (g:=re.search(r'Maximum resident set size \(kbytes\): (\d+)',f.read_text()))]
        self.summary['checks']=dict(input_lists=len(manifests),SDF_elabs=timing,max_step_rss_KiB=max(mem))
    def run(self):
        for task in [self.proof,self.startup,self.differential,self.residual,self.minimal,self.census]:
            log(task.__name__);task()
        stamp(self.path,sorted(self.sources|{Path(__file__),A/'lib_address.py',A/'origins.py',A/'rescope.py'}))
        write(self.path/'checked.json',self.summary);log('VERIFIED',self.summary)
if __name__=='__main__':Audit(A/sys.argv[1]).run()
