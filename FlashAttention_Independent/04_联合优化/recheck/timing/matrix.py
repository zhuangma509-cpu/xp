"""3 real CELLs, only three logical connection forms varied. 1 means original partial-width concatenation.
Run from recheck/timing under "source setup.sh" with a new output name."""
from replay import *
from micro import trial
import shutil
def variant(shape,inside=False):
    v=(P/'actual/micro.v').read_text()
    if shape[0]=='1':v=v.replace('.DI(di)',".DI({3'b0,di[0]})")
    if shape[1]=='1':v=v.replace('.S(s)',".S({2'b0,s[1],s[0]})")
    if shape[2]=='1':
        v=v.replace('wire [3:0] o,co;', 'wire [3:2] top; wire [21:20] low; wire [3:0] o,co; assign o={top,low};')
        v=v.replace('.O(o)', '.O({top,low})')
    if inside:
        for c,l in cases:
            p='\\'+PIN['last2'][0]+' .'
            args=','.join(p+n for n in 'CI DI S CI_in DI_in S_in CO_fb O CO'.split())
            v=v.replace(f'module cord{l};',f'module cord{l};\nalways @({args}) $display("INT {l} %0t %b %b %b %b %b %b %b %b %b",$time,{args});')
    return v
def verify():
    head,table,top=sdf_blocks()
    raw=(P/'actual/cells.sdf').read_text()
    assert raw=='\n(CELL '.join([head]+[table[joined(l,'last2')] for c,l in cases])+'\n)\n'
    assert raw.count('(INTERCONNECT')==0 and raw.count('(IOPATH ')==18 and raw.count('(PATHPULSE (50.0))')==3
    d=allpins()
    for c,l in cases:
        assert [list(row) for row in seq(d,c,l,'last2')]==json.loads((P/'actual/pin_stimulus.json').read_text())[str(l)+'_last2']
    return d
def run(out,tests):
    out.mkdir()
    d=verify()
    stamp(out,[Path(__file__),P/'incident.py',P/'replay.py',P/'micro.py',P/'actual/cells.sdf',P/'actual/micro.v',P/'actual/pin_stimulus.json',M/'post_time.sdf',T/'events.txt',G/'pins.json'])
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('DI_S_O_switches cycle lane window ideal full replay ci di s full_O_changes replay_O_changes all_O10_edges_same all_input_edges_same all_O_CO_edges_same'.split())
        for shape,mode in tests:
            name=shape+'_'+mode;v=out/(name+'.v')
            v.write_text(variant(shape))
            sim=trial(out/name,mode,'micro',v,P/'actual/cells.sdf')
            rows=compare(sim,d,out/name,name,False)
            for row in rows:w.writerow(row)
            f.flush()
    print(datetime.datetime.now())
if __name__=='__main__':
    modes=[('111','paired'),('000','paired'),('001','paired'),('110','paired'),('010','paired'),('101','paired'),('100','paired'),('011','paired'),('111','ug900'),('000','ug900'),('111','two')]
    if len(sys.argv)>2:modes=[s.split('_',1) for s in sys.argv[2:]]
    run(P/sys.argv[1],modes)
