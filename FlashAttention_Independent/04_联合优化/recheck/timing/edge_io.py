"""Source-port replay. Reuse the exact three DUT CELL records, 4 unmodified destination paths per lane.
Only driver names are changed to zero-delay source buffers unless noted."""
import argparse
from replay import *
from micro import trial
def make(out,d,internals):
    head,table,top=sdf_blocks()
    lines=(P/'actual/micro.v').read_text().splitlines()
    cells=(P/'actual/cells.sdf').read_text().rsplit(')',1)[0]
    forline=[];links=[]
    for c,l in cases:
        i=lines.index(f'module cord{l};')
        lines[i+1]='reg ci;reg [3:0] di,s; wire c2,d2,s2,s3; LUT1 #(.INIT(2\'h2)) xi(.I0(ci),.O(c2)), xd(.I0(di[0]),.O(d2)), xs(.I0(s[0]),.O(s2)), xt(.I0(s[1]),.O(s3));'
        lines[i+2]=lines[i+2].replace('.CI(ci)','.CI(c2)').replace('.DI(di)','.DI({3\'b0,d2})').replace('.S(s)','.S({2\'b0,s3,s2})')
        p='\\'+PIN['last2'][0]+' .'
        if internals:
            v=','.join(p+n for n in ['CI','DI','S','CI_in','DI_in','S_in','CO_fb','O','CO'])
            lines[i+3]+=f'\nalways @({v}) $display("INSIDE {l} %0t %b %b %b %b %b %b %b %b %b",$time,{v});'
        target=joined(l,'last2')
        for line in top.splitlines():
            if not line.lstrip().startswith('(INTERCONNECT '):continue
            k=line.replace('\\','').split()[2]
            if k.rsplit('/',1)[0]!=target:continue
            before=line.split()[1]
            after=before.rsplit('/',2)[0]+'/'+{'CI':'xi','DI[0]':'xd','S[0]':'xs','S[1]':'xt'}[k.rsplit('/',1)[1]]+'/O'
            links.append(line.replace(before,after))
    assert len(links)==12
    text=cells+'(CELL '+top.split('      (INTERCONNECT',1)[0]+'\n'.join(links)+'\n)\n)\n)\n)\n)\n'
    assert text.count('(')==text.count(')')
    (out/'micro.v').write_text('\n'.join(lines)+'\n')
    (out/'cells.sdf').write_text(text)
    stamp(out,[Path(__file__),P/'actual/micro.v',P/'actual/cells.sdf',P/'replay.py',P/'incident.py',M/'post_time.sdf',T/'events.txt',G/'pins.json',out/'micro.v',out/'cells.sdf'])
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);p.add_argument('--internals',action='store_true');a=p.parse_args();out=a.out.resolve();out.mkdir()
    d=allpins();make(out,d,a.internals)
    sim=trial(out/'paired','paired','micro',out/'micro.v',out/'cells.sdf')
    rows=compare(sim,d,out/'paired','paired',False)
    emit_csv(out,'summary','mode cycle lane window ideal full replay ci di s full_O_changes replay_O_changes all_O10_edges_same all_input_edges_same all_O_CO_edges_same',rows)
    print(datetime.datetime.now())
