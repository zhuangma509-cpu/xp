"""UG900 startup microcases. Keep original guard_replay stimulus and primitive identity, balance complete cells, vary only SDF pulse limits."""
from incident import *
from micro import trial
from sweep import ranges
from xrun import SRC
def main(out):
    out.mkdir();inputs=[Path(__file__),P/'micro.py',HERE/'guard_replay.v',SRC/'glbl.v']
    source=out/'test.v'
    raw=(HERE/'guard_replay.v').read_text()
    assert raw.count('GUARD_END')==1
    source.write_text(raw.replace('GUARD_END','MICRO_END'))
    inputs.append(source)
    cases=[]
    for side in ['slow','fast']:
        slow=side=='slow'
        name='post_time.sdf' if slow else 'post_time_fast.sdf'
        old=HERE/'replay_guard6_live'/name
        real=M/name
        inputs.extend([old,real])
        body=old.read_text()
        for chunk in body.rsplit(')',1)[0].strip().split('\n(CELL ')[1:]:
            assert ('\n(CELL '+chunk) in real.read_text()
        assert body.count('(PATHPULSE (50.0))')==2
        a,b=body.rsplit('\n(CELL ',1)
        token='(PATHPULSE (50.0))'
        def alter(repl):return (a+'\n(CELL '+b.replace(token,repl)) if slow else (a.replace(token,repl)+'\n(CELL '+b)
        for style,mode,text in [('UG900','ug900',body),('paired','paired',body),('one_removed','ug900',alter('')),('both_removed','ug900',body.replace(token,'')),('zero','ug900',alter('(PATHPULSE (0.0))')),('limit20','ug900',alter('(PATHPULSE (20.0))')),('limit40','ug900',alter('(PATHPULSE (40.0))'))]:
            sdf=out/(side+'_'+style+'.sdf');sdf.write_text(text)
            inputs.append(sdf)
            cases.append((side,style,mode,sdf))
    stamp(out,inputs)
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('corner mode edit actual_gap_ps expected observed n_bad_init n_bad_gaps wrong_gaps_ps'.split())
        for side,style,mode,sdf in cases:
            slow=side=='slow';fld=2 if slow else 3
            simulation=trial(out/(side+'_'+style),mode,'guard_replay',source,sdf,field='max' if slow else 'min')
            lines=simulation.splitlines()
            sample=next(l.split() for l in lines if l.startswith('FIRST ' if slow else 'NEXT '))
            assert sample[1:-1]==(['545000','000'] if slow else ['593000','0000','0010'])
            initial='1' if slow else '0001'; end='0' if slow else '0010'
            starts=[l for l in lines if l.startswith('BEFORE ') and l.split()[fld]!=initial]
            results=[l.split() for l in lines if l.startswith('AFTER ')]
            assert len(results)==201
            gaps=[int(l[1]) for l in results if l[fld]!=end]
            row=[side,mode,style,29 if slow else 15,end,sample[-1],len(starts),len(gaps),ranges(gaps)]
            print(row,flush=True);w.writerow(row);f.flush()
    print(datetime.datetime.now())
if __name__=='__main__':main(P/sys.argv[1])
