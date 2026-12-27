"""Check selected simprimitive enables on an ECO DSP cell using deliberately bad stimulation.
This is a library test, not a DUT test. CEP timing alarms are expected positive controls.
"""
import argparse,re,json,csv,hashlib
from pathlib import Path
from xrun import stamp,run,trim,HIST,SRC,LIBS,TRANSPORT,EXTRA
from annotations import parser

CELL='lane[0].pe[3].acc_reg[0][3]'
CELL_ID='core/array/'+CELL
FIX=HIST/'research/sdf/dsp02'
PINS=['A[12]','B[12]','OPMODE[4]','CEP']

def extract(models,out):
    out.mkdir(parents=True)
    net=(models/'post_time.v').read_text()
    pos=net.index('    \\'+CELL+' \n')
    cell=net[net.rindex('  DSP48E1 #(',0,pos):net.index(';',pos)+1]
    fixture=FIX/'dsp.v'
    assert cell in fixture.read_text()
    wave=net.split('module wave\n')[1].split('endmodule')[0]
    instances=re.findall(r'(?ms)^  DSP48E1 #\((.*?)\n    \\(\S+) \n(.*?);',wave)
    assert len(instances)==64
    common=['.AREG(0)','.BREG(0)','.MREG(1)','.PREG(1)',".CECTRL(1'b0)"]
    common=[x.replace(' ','') for x in common]
    for params,name,ports in instances:
        norm=''.join((params+ports).split())
        for field in common: assert field in norm,(field,name)
    files=[Path(__file__),models/'post_time.v',fixture,SRC/'glbl.v']
    result={'active_DSPs':64,'parameters':common,'instance':CELL_ID,'fixture_cell_exact':True}
    for f in ('post_time.sdf','post_time_fast.sdf'):
        path=models/f
        chunks=path.read_text().split('\n(CELL ')
        found=[b for b in chunks[1:] if b.split('(INSTANCE ',1)[1].split(')',1)[0].replace('\\','')==CELL_ID]
        assert len(found)==1
        block=found[0]
        text='\n(CELL '.join([chunks[0],block])+'\n)\n'
        assert text.count('(')==text.count(')')
        (out/f).write_text(text)
        strip=lambda s:sorted(x.strip() for x in s.splitlines() if x.strip().startswith('('))
        a=strip((FIX/f).read_text().split('\n(CELL ')[1])
        b=strip(block)
        result[f]={'identical_records_to_dsp02':a==b,'checks':len(parser.checkpat.findall(block))}
        files.extend([path,FIX/f,out/f])
    print(result,flush=True)
    (out/'extract.json').write_text(json.dumps(result,indent=2)+'\n')
    stamp(out,files)

def launch(out,corner):
    trial=out/corner
    trial.mkdir()
    f=out/('post_time.sdf' if corner=='slow' else 'post_time_fast.sdf')
    xmin='-sdfmax' if corner=='slow' else '-sdfmin'
    checks={}
    for typ,e,p,c,clk,setup,hold in parser.checkpat.findall(f.read_text()):
        for pin in parser.expand(p):
            checks[(pin,e)]=tuple(parser.triplet(t)[2 if corner=='slow' else 0]/10 for t in (setup,hold))
    run(trial,'compile',['xvlog',FIX/'dsp.v',SRC/'glbl.v'])
    elab=run(trial,'elaborate',['xelab','-debug','all','work.dsp_fixture','work.glbl','-L','work',*LIBS,
                       xmin,'/dsp_fixture/dut='+str(f),*TRANSPORT,*EXTRA,'-s','test','-mt','2'])
    assert elab.count('SDF backannotation was successful')==1
    sim=run(trial,'simulate',['xsim','test','-runall'])
    assert 'DSP_COMPLETE' in sim and 'Fatal:' not in sim
    data={}
    alerts={}
    tries=[]
    for row in sim.splitlines():
        if row.startswith('ENABLE '):
            t,*values=map(int,re.findall(r'=(\d+)',row))
            assert len(values)==8
            data[t]=values
        if row.startswith('WARNING:'):
            hit=re.search(r'Timing violation .*?Ref Event Time Stamp: (\d+) ps',row)
            assert hit,row
            alerts[int(hit[1])]=row
        if row.startswith('TRY '): tries.append(list(map(int,re.findall(r'=(\d+)',row))))
    dev=[]
    for i,lead,k,t in tries:
        state=data[t]
        before=data[t-14000]
        assert [j for j in range(4) if state[4+j]!=before[4+j]]==[i]
        edge='pos' if state[4+i] else 'neg'
        pin=PINS[i]
        setup,hold=checks[pin,edge]
        event=dict(pin=pin,lead_ps=lead,clock_ps=t,edge=edge,setup_ps=setup,hold_ps=hold,
                   in_signed_window=int(-hold<lead<setup),enabled=state[i],alarm=int(t in alerts))
        dev.append(event)
    with (trial/'samples.csv').open('x') as f:
        writer=csv.DictWriter(f,list(dev[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(dev)
    assert len(dev)==32 and sum(e['alarm'] for e in dev)==len(alerts)
    summary={}
    for pin in PINS:
        rows=[x for x in dev if x['pin']==pin]
        summary[pin]=dict(cases=len(rows),enabled=sum(e['enabled'] for e in rows),
                          inside=sum(e['in_signed_window'] for e in rows),alarms=sum(e['alarm'] for e in rows))
    print(corner,summary,flush=True)
    (trial/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    trim(trial)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--models',type=Path)
    p.add_argument('--runs',nargs='+',choices=['slow','fast'])
    args=p.parse_args()
    root=args.out.resolve()
    if args.models: extract(args.models.resolve(),root)
    for mode in args.runs or []: launch(root,mode)
