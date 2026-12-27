"""Compare the control/address cone to the first frame of RTL, including the done-low edge."""
from pathlib import Path
from xrun import stamp
import sys,json

def read(path,last):
    data=[line.lower().split() for line in path.read_text().splitlines()]
    out=[]
    for row in data:
        if int(row[1])>last: break
        out.append(row[:8] if row[7]=='00' else row[:9])
    return out

def main(trace,gate,out):
    out.mkdir(parents=True)
    cfg=json.loads((gate/'config.json').read_text())
    end=553000+(cfg['cycles']+1)*14000
    rtl=gate/'rtl/samples.txt'
    expected=read(rtl,end)
    assert expected[-1][:8]==['e',str(end),'1','0','0','0','0','00']
    assert sum(row[5]=='1' for row in expected)==2
    files=[rtl,Path(__file__),gate/'config.json']
    report={}
    for mode in ['slow','fast','slow-extra','fast-extra']:
        test=trace/mode/'samples.txt'
        got=read(test,end)
        assert len(got)==len(expected)
        files.append(test)
        eq=0
        for a,b in zip(got,expected):
            if a!=b: break
            eq+=1
        report[mode]=dict(boundaries=len(expected),matched_prefix=eq,
                        first_difference=None if eq==len(expected) else [got[eq],expected[eq]],
                        read_edges=sum(row[0]=='e' and row[7]=='ff' and row[6]=='0' for row in got),
                        write_edges=sum(row[0]=='e' and row[7]=='ff' and row[6]=='1' for row in got))
        print(mode,report[mode],flush=True)
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    stamp(out,files)
if __name__=='__main__': main(*(Path(s).resolve() for s in sys.argv[1:]))
