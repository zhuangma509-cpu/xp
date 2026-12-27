"""Describe the first failure of gate.py without changing any gate output."""
import sys,json,re
from pathlib import Path
from xrun import stamp

def lines(f):
    return [s.lower().split() for s in f.read_text().splitlines()]

def compare(a,b,filtering):
    n=0
    first=None
    for l,r in zip(a,b):
        if filtering(l)!=filtering(r):
            first={'got':l,'expected':r}
            break
        n+=1
    return dict(compared=min(len(a),len(b)),matched_prefix=n,actual_length=len(a),
                expected_length=len(b),first_difference=first)

def active(s):
    tag,t,rst,start,busy,done,wr,en,addr,wd,rd=s
    return s[:8]+([] if en=='00' else [addr,wd if wr=='1' else rd])

def inspect(root,out,mode):
    sim=root/mode
    data={'mode':mode}
    assert not (out/mode).exists()
    (out/mode).mkdir()
    files=[Path(__file__),root/'expected_bus.txt',root/'rtl/samples.txt',sim/'result.json']
    data['overall']=json.loads((sim/'result.json').read_text())['status']
    for f in ['simulate.log','samples.txt','bus.txt','output.mem']:
        if (sim/f).is_file(): files.append(sim/f)
    stamp(out/mode,files)
    if (sim/'simulate.log').is_file():
        msg=(sim/'simulate.log').read_text().splitlines()
        data['events']=[row for row in msg if re.search(
            r'^(?:Fatal:|Error:|Time:|Time\s+:|FINISHED|START |RESULT |ABORT |BOUNDARY_CHANGE|BUSY_RISE |DONE_RISE )',row)]
    if (sim/'bus.txt').is_file():
        d=compare(lines(sim/'bus.txt'),lines(root/'expected_bus.txt'),lambda s:s)
        data['bus']=d
    if (sim/'samples.txt').is_file():
        a=lines(sim/'samples.txt')
        b=lines(root/'rtl/samples.txt')
        d=compare(a,b,active)
        data['monitor']=d
        if d['first_difference']:
            got=d['first_difference']['got']
            edge=int(got[1])+(2000 if got[0]=='b' else 0)
            stamps=[int(l[1]) for l in b if l[3]=='1' and l[0]=='e' and int(l[1])<=edge]
            assert (edge-553000)%14000==0
            d.update(edge_ps=edge,frame=len(stamps)-1,cycle=1+(edge-stamps[-1])//14000 if stamps else None)
        data['end']=a[-2:]
    if (sim/'output.mem').is_file():
        result=(sim/'output.mem').read_text().lower().split()
        data['result_words']=len(result)
        data['unknown_words']=sum(bool(re.search('[xz]',w)) for w in result)
    (out/mode/'explain.json').write_text(json.dumps(data,indent=2)+'\n')
    print(mode,data['overall'],'bus',data.get('bus',{}).get('matched_prefix'),
          'samples',data.get('monitor',{}).get('matched_prefix'),
          'first edge',data.get('monitor',{}).get('edge_ps'),
          'frame',data.get('monitor',{}).get('frame'),
          'cycle',data.get('monitor',{}).get('cycle'),
          'unknown words',data.get('unknown_words'),flush=True)

if __name__=='__main__':
    root,out=map(Path,sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    for mode in sys.argv[3:]:
        inspect(root,out,mode)
