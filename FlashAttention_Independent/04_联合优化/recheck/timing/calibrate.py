"""Audit individual CARRY4 O paths. Separate single input toggles by > 2 ns.
Controlled SDF record permutations alter no path value. Never used for acceptance."""
from matrix import *
from collections import defaultdict
probes=[('CI',0,'0000','1000'),('S[0]',0,'0000','0001'),('S[1]',1,'0000','0010'),('S[0]',1,'1000','1001'),('CI',1,'0001','1001'),('DI[0]',1,'0000','0100')]
def code(out,shape,d):
    v=variant(shape)
    source=[v[:v.index('module cord2;')].replace('5100000','30000000')]
    for c,l in cases:
        name=f'module cord{l};'
        local=v.split(name)[1].split('endmodule')[0]
        source.append(name+local[:local.index('always')])
        p='\\'+PIN['last2'][0]+' .'
        source.append(f'integer k,n;always @({p}O) if(n>0) $display("CAL {l} %0d %0t %b",n,$time,{p}O);')
        source.append('initial begin n=0; #150000;')
        for j,(_,_,a,b) in enumerate(probes):
            def token(x):return "9'b"+x[0]+'000'+x[1]+'00'+x[2:]
            source.append(f'n=0; {{ci,di,s}}={token(a)}; #2500;')
            for step,y in enumerate([b,a]):
                i=2*j+1+step
                source.append(f'n={i}; $display("INIT {l} {i} %0t %b",$time,o);')
                source.append(f'{{ci,di,s}}={token(y)}; #2500; $display("END {l} {i} %0t %b",$time,o);')
        source.append('n=0;')
        vals=seq(d,c,l,'last2');tr=5 if l==2 else 3
        def drive(j):
            t,i,cy,di,s=vals[j]
            return f"{{ci,di,s}}=9'b{i}{di}{s};"
        wanted=carry(vals[-1][1:])[0][-2:]
        for shift in range(-tr+1,0):
            source.append('for(k=0;k<=500;k=k+1) begin')
            source.append('#1500; '+drive(-tr-1)+' #1500;')
            for j in range(-tr,0):
                if j==shift:source.append('#(k);')
                elif j!=-tr:source.append(f'#{vals[j][0]-vals[j-1][0]};')
                source.append(drive(j))
            source.append(f'#1500; $display("SW {l} {shift} %0d {wanted} %b",k,o[1:0]);end')
        source.append('end\nendmodule\n')
    (out/(shape+'.v')).write_text('\n'.join(source))
def sdf_copy(variant):
    s=(P/'actual/cells.sdf').read_text()
    lines=s.splitlines()
    ids=[k for k,v in enumerate(lines) if 'IOPATH' in v];assert len(ids)==18
    order={'normal':[0,1,2,3,4,5],'reverse':[5,4,3,2,1,0],'S1_last':[0,1,3,2,4,5],'CI0_last':[1,2,3,4,5,0]}[variant]
    result=lines.copy()
    for i in [0,6,12]:
        for k,j in enumerate(order):result[ids[i+k]]=lines[ids[i+j]]
    text='\n'.join(result)+'\n'
    assert sorted(lines)==sorted(text.splitlines())
    if variant=='normal':assert text==s
    return text
def parse(text,field,label,sim,d,w,a):
    from sweep import ranges
    lines=[v.split() for v in sim.splitlines() if v.startswith(('CAL ','INIT ','END ','SW '))]
    for c,l in cases:
        block=next(k for k in text.split('(CELL ') if joined(l,'last2') in k.replace('\\',''))
        arc=re.findall(r'\(IOPATH (\S+) O\[(\d)\] \(([^)]+)\) \(([^)]+)\)\)',block)
        assert len(arc)==6
        vals=seq(d,c,l,'last2')
        by_pin=defaultdict(list)
        delays={}
        for pin,bit,rise,fall in arc:
            assert rise==fall
            value=float(rise.split(':')[0 if field=='min' else 2]);by_pin[pin.split('[')[0]].append(value);delays[pin,int(bit)]=value
        for z,(pin,bit,lo,hi) in enumerate(probes):
            for step in (0,1):
                j=2*z+1+step
                events=[u for u in lines if u[0]!='SW' and u[1]==str(l) and u[2]==str(j)]
                assert events[0][0]=='INIT' and events[-1][0]=='END'
                started=int(events[0][3]);prev=events[0][4][-1-bit]
                changes=[]
                for item in events[1:-1]:
                    v=item[4][-1-bit]
                    if v!=prev:changes.append((int(item[3])-started,v));prev=v
                assert len(changes)==1 and prev==events[-1][4][-1-bit]
                nr,pol=changes[0]; alternatives=by_pin[pin.split('[')[0]]
                w.writerow([label,c,l,field,pin,bit,'fall' if step else 'rise','rise' if pol=='1' else 'fall',delays[pin,bit],max(alternatives),alternatives[-1],nr,int(nr==delays[pin,bit]),int(nr==max(alternatives)),int(nr==alternatives[-1])])
        for shift in range(-4 if l==2 else -2,0):
            lines2=[u for u in lines if u[0]=='SW' and u[1]==str(l) and u[2]==str(shift)]
            assert len(lines2)==501
            dt=vals[shift][0]-vals[shift-1][0]
            a.writerow([label,c,l,shift,dt,lines2[dt][4],lines2[dt][5],ranges([int(u[3]) for u in lines2 if u[4]!=u[5]]),ranges([int(u[3]) for u in lines2 if 'x' in u[5]])])
def main(out):
    out.mkdir();d=verify()
    for shape in ['111','110']:code(out,shape,d)
    for v in ('normal','reverse','S1_last','CI0_last'):(out/(v+'.sdf')).write_text(sdf_copy(v))
    stamp(out,[Path(__file__),P/'micro.py',P/'matrix.py',P/'sweep.py',P/'actual/cells.sdf',P/'actual/micro.v',out/'111.v',out/'110.v'])
    with (out/'arcs.csv').open('x') as f,(out/'sweeps.csv').open('x') as g:
        w=csv.writer(f,lineterminator='\n');a=csv.writer(g,lineterminator='\n')
        w.writerow('mode cycle lane field input output input_edge output_edge arc_ps max_per_vector_ps final_entry_ps observed_ps arc_match max_match final_match'.split())
        a.writerow('mode cycle lane event_offset original_gap_ps expected original_obs bad_gaps_ps x_gaps_ps'.split())
        configs=[('111','paired','normal','max'),('110','paired','normal','max'),('111','ug900','normal','max'),('111','paired','reverse','max'),('111','paired','S1_last','max'),('111','paired','CI0_last','max'),('111','paired','normal','min'),('111','ug900','reverse','max')]
        for shape,mode,layout,field in configs:
            label='_'.join([shape,mode,layout,field]);sdf=out/(layout+'.sdf')
            sim=trial(out/label,mode,'micro',out/(shape+'.v'),sdf,field=field)
            parse(sdf.read_text(),field,label,sim,d,w,a);f.flush();g.flush()
    print(datetime.datetime.now())
if __name__=='__main__':main(P/sys.argv[1])
