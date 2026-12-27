"""Counterfactual trailing windows and timing-path sensitivity using the same 18 SDF arcs."""
from pathlib import Path
import csv,sys,datetime,re,json
from collections import defaultdict
from matrix import P, verify, stamp, cases, variant, seq, trial, carry, emit_csv
def setup(out,shape,d):
    v=variant(shape)
    source=[v[:v.index('module cord2;')].replace('5100000','40000000')]
    for c,l in cases:
        name=f'module cord{l};'
        local=v.split(name)[1].split('endmodule')[0]
        source.append(name+local[:local.index('always')])
        source.append(f'integer k,active; always @(o) if(active>0) $display("CAL {l} %0d %0t %b",active,$time,o);')
        source.append('initial begin active=0; #150000;')
        vals=seq(d,c,l,'last2')
        def drive(j):
            t,i,_,di,s=vals[j]
            return f"{{ci,di,s}}=9'b{i}{di}{s};"
        truth=carry(vals[-1][1:])[0][-2:]
        for n in range(1,len(vals)):
            source.append('#1500; '+drive(-n-1)+' #1500;')
            for j in range(-n,0):
                if j!=-n:source.append(f'#{vals[j][0]-vals[j-1][0]};')
                source.append(drive(j))
            source.append(f'#1500; $display("SUFFIX {l} {n} {truth} %b",o[1:0]);')
        for n in [2,3,4]:
            source.append('for(k=0;k<=550;k=k+1) begin')
            source.append('#1500; '+drive(-n-1)+' #1500;')
            for j in range(-n,0):
                if j==-1:source.append('#(k);')
                elif j!=-n:source.append(f'#{vals[j][0]-vals[j-1][0]};')
                source.append(drive(j))
            source.append(f'#1500; $display("SWEEP {l} {n} %0d {truth} %b",k,o[1:0]);end')
        # ci di0 s1 s0 independently sensitize each of the 6 possible annotated paths
        pattern=['0000','1000','0000','0001','0000','0010','1000','1001','0001','1001','0000','0100']
        for k in range(6):
            a,b=pattern[2*k:2*k+2]
            def token(x):return '9\'b'+x[0]+'000'+x[1]+'00'+x[2:]
            source.append(f'active=0; {{ci,di,s}}={token(a)}; #2500; active={k+1}; $display("INIT {l} {k+1} %0t %b",$time,o);')
            source.append(f'{{ci,di,s}}={token(b)}; #2500; $display("DONE {l} {k+1} %0t %b",$time,o);')
        source.append('active=0;end\nendmodule\n')
    (out/(shape+'.v')).write_text('\n'.join(source))
def ranges(v):
    if not v:return ''
    start=p=v[0]; out=[]
    for i in v[1:]:
        if i>p+1:out.append(f'{start}..{p}');start=i
        p=i
    return '|'.join(out+[f'{start}..{p}'])
def parse(sim,label,d,writer,cal):
    lines=[s.split() for s in sim.splitlines() if s.startswith(('SUFFIX ','SWEEP ','CAL ','INIT ','DONE '))]
    for c,l in cases:
        items=[s for s in lines if s[1]==str(l)]
        v=seq(d,c,l,'last2')
        dt=v[-1][0]-v[-2][0]
        wrong=[int(s[2]) for s in items if s[0]=='SUFFIX' and s[3]!=s[4]]
        assert len([s for s in items if s[0]=='SUFFIX'])==len(v)-1
        for n in [2,3,4]:
            results=[s for s in items if s[0]=='SWEEP' and s[2]==str(n)]
            assert len(results)==551
            failures=[int(s[3]) for s in results if s[4]!=s[5]]
            xs=[int(s[3]) for s in results if 'x' in s[-1]]
            row=[label,c,l,ranges(wrong),n,dt,results[dt][4],results[dt][5],ranges(failures),ranges(xs)]
            writer.writerow(row)
            print(row,flush=True)
        for idx,(pin,bit) in enumerate([('CI',0),('S[0]',0),('S[1]',1),('S[0]',1),('CI',1),('DI[0]',1)],1):
            events=[s for s in items if s[0] in ('INIT','DONE','CAL') and s[2]==str(idx)]
            assert events[0][0]=='INIT' and events[-1][0]=='DONE'
            t=int(events[0][3]);old=events[0][4];changes=[]
            for s in events[1:-1]:
                if s[4][-1-bit]!=old[-1-bit]:changes.append(int(s[3])-t)
                old=s[4]
            spec=[219,228,210,403,323,422] if l==2 else [222,223,205,400,334,407]
            cal.writerow([label,c,l,pin,bit,spec[idx-1],changes,events[0][4],events[-1][4]])
def main(out):
    out.mkdir();d=verify()
    for shape in ['111','110']:setup(out,shape,d)
    p=P/'actual/cells.sdf'
    (out/'no.sdf').write_text(p.read_text().replace('(PATHPULSE (50.0))',''))
    (out/'common.sdf').write_text(re.sub(r'\([0-9.]+:[0-9.]+:[0-9.]+\)','(300:300:300)',p.read_text()))
    stamp(out,[Path(__file__),P/'matrix.py',P/'micro.py',P/'actual/micro.v',p,out/'111.v',out/'110.v',out/'no.sdf',out/'common.sdf'])
    with (out/'summary.csv').open('x') as f,(out/'dynamic.csv').open('x') as ff:
        w=csv.writer(f,lineterminator='\n');cal=csv.writer(ff,lineterminator='\n')
        w.writerow('tag cycle lane failing_suffix_lengths suffix_length true_last_gap_ps ideal at_true_gap wrong_last_gaps_ps unknown_last_gaps_ps'.split())
        cal.writerow('tag cycle lane pin out_bit orig_max_ps observed_changes_ps init end'.split())
        for shape,mode,sdf in [('111','paired',p),('110','paired',p),('111','ug900',p),('111','two',p),('111','paired',out/'no.sdf'),('111','paired',out/'common.sdf'),('111','paired',None),('110','ug900',p)]:
            label=shape+'_'+mode+'_'+(sdf.stem if sdf else 'absent')
            sim=trial(out/label,mode,'micro',out/(shape+'.v'),sdf)
            parse(sim,label,d,w,cal);f.flush();ff.flush()
    print(datetime.datetime.now())
if __name__=='__main__':main(P/sys.argv[1])
