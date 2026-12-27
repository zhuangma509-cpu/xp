"""Find LUTs with known stable inputs but unresolved or incorrect outputs at 545 ns."""
from pathlib import Path
from collections import defaultdict
import re,sys,json,csv
from xrun import stamp

def init(root):
    kinds=json.loads((root/'pins.json').read_text())
    code=(root/'cone.v').read_text()
    cells={}
    for mod,body in re.findall(r'^module (\S+)\n(.+?)^endmodule',code,re.M|re.S):
        for n,b,name in re.findall(r"LUT([1-6]) #\(\s*\.INIT\(\d+'h(\w+)\)\)\s+(\S+)\s+\(",body):
            key={'flash_attention_top':'','online':'core/','wave':'core/array/','opt_sm':'core/sm/'}[mod]+name.lstrip('\\')
            assert kinds[key]['kind']=='LUT'+n and key not in cells
            cells[key]=int(n),int(b,16)
    assert len(cells)==sum(k['kind'].startswith('LUT') for k in kinds.values())
    return cells

def assess(root,out,modes):
    out.mkdir(parents=True)
    cells=init(root)
    records=[]
    files=[Path(__file__),root/'pins.json',root/'cone.v']
    for mode in modes:
        src=root/mode/'events.txt'
        files.append(src)
        snapshot={}
        changes=defaultdict(list)
        for line in src.open():
            tag,t,name,val=line.split()
            if int(t)>545000: break
            if tag=='B': snapshot[name]=val
            else:
                cell,pin=name.rsplit('/',1)
                if cell in cells: changes[cell].append(f'{t}:{pin}={val}')
        unresolved=0
        tested=0
        for cell,(n,b) in cells.items():
            ins=''.join(snapshot[f'{cell}/I{i}'] for i in reversed(range(n)))
            if re.search('[xz]',ins): continue
            exp=str((b>>int(ins,2))&1)
            obs=snapshot[cell+'/O']
            tested+=1
            if exp!=obs:
                unresolved+=1
                records.append([mode,cell,n,hex(b),ins,exp,obs,' '.join(changes[cell])])
        print(mode,'total',len(cells),'known inputs',tested,'unresolved',unresolved,flush=True)
    with (out/'lut.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['mode','cell','N','INIT','input_Nminus1_to_0','ideal','observed','events_ps'])
        w.writerows(records)
    stamp(out,files)

if __name__=='__main__': assess(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3:])
