"""Replay the guard6 failures using two original SDF CELLs and no interconnect."""
import re,sys,csv
from pathlib import Path
from xrun import HERE,LIBS,TRANSPORT,EXTRA,run,trim,stamp,SRC
from standalone import points

def main(root,out):
    out.mkdir(parents=True)
    source=HERE/'guard_replay.v'
    names={'core/addr[79]_INST_0_i_2','sram_addr[4]_INST_0'}
    evidence=[source,Path(__file__),HERE/'xrun.py',HERE/'standalone.py',root/'cone.v',SRC/'glbl.v']
    for tag in ['post_time.sdf','post_time_fast.sdf']:
        raw=(root/tag).read_text()
        blocks=raw.split('\n(CELL ')
        relevant=[b for b in blocks[1:] if b.split('(INSTANCE ',1)[1].split(')',1)[0].replace('\\','') in names]
        assert len(relevant)==2
        text='\n(CELL '.join([blocks[0]]+relevant)+'\n)\n'
        assert text.count('(')==text.count(')') and text.count('PATHPULSE (50.0)')==2
        (out/tag).write_text(text)
        evidence.extend([root/tag,out/tag])
    expected=[(1697,'I1','0'),(4137,'I0','0'),(4166,'I2','0')]
    fast=[(363,'DI[3]','0'),(392,'DI[0]','0'),(449,'DI[1]','0'),(511,'DI[2]','0'),
          (545,'S[2]','0'),(569,'S[0]','0'),(584,'S[3]','0'),(631,'S[1]','0'),
          (567569,'S[0]','1'),(581554,'S[1]','1'),(581569,'S[0]','0')]
    for side,name,wanted in [('slow','sram_addr[4]_INST_0',expected),('fast','core/addr[79]_INST_0_i_2',fast)]:
        file=root/(side+'-extra')/'events.txt'
        evidence.append(file)
        obtained=[]
        for row in file.open():
            a,t,pin,v=row.split()
            if int(t)>593000: break
            if a=='V' and pin.rsplit('/',1)[0]==name:
                key=pin.rsplit('/',1)[1]
                if key.startswith(('I','S','DI')): obtained.append((int(t),key,v))
        assert obtained==wanted,(name,obtained)
    stamp(out,evidence)
    with (out/'summary.csv').open('x') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['corner','mode','focus','expected','observed','bad_initializations','bad_intervals_ps'])
        for corner in ['slow','fast']:
            slow=corner=='slow'
            sdf=out/('post_time.sdf' if slow else 'post_time_fast.sdf')
            for mode in ['extra','base']:
                trial=out/(corner+'-'+mode);trial.mkdir()
                flags=['-sdfmax' if slow else '-sdfmin','/guard_replay/dut='+str(sdf),*TRANSPORT]
                if mode=='extra': flags+=EXTRA
                run(trial,'compile',['xvlog',source,SRC/'glbl.v'])
                elab=run(trial,'elaborate',['xelab','work.guard_replay','work.glbl',*LIBS,*flags,'-s','test','-mt','2'])
                assert elab.count('SDF backannotation was successful')==1
                sim=run(trial,'simulate',['xsim','test','-runall'])
                assert 'GUARD_END' in sim and 'Fatal:' not in sim
                field=2 if slow else 3
                first=next(l.split() for l in sim.splitlines() if l.startswith('FIRST ' if slow else 'NEXT '))
                assert first[1:-1]==(['545000','000'] if slow else ['593000','0000','0010'])
                expr='1' if slow else '0001'
                final='0' if slow else '0010'
                badinit=[l for l in sim.splitlines() if l.startswith('BEFORE ') and l.split()[field]!=expr]
                results=[l.split() for l in sim.splitlines() if l.startswith('AFTER ')]
                assert len(results)==201
                gaps=[int(l[1]) for l in results if l[field]!=final]
                row=[corner,mode,'LUT3' if slow else 'CARRY4',final,first[-1],len(badinit),points(gaps)]
                writer.writerow(row);f.flush()
                print(*row,flush=True)
                trim(trial)
if __name__=='__main__':main(*(Path(a).resolve() for a in sys.argv[1:]))
