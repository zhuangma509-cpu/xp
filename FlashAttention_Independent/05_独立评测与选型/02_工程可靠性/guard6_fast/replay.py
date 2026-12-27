"""Exact guard6 Fast MIN driven trace, suffix isolation, topology controls."""
from case_tools import *
ID='238'
CYCLE=255
TARGET='core/math[2].unit/step[13].sampled.bb_reg[4]_srl2_i_2'
def source(shape,seq):
    path=chr(92)+TARGET.split('/')[-1]+' .'
    params=','.join(path+p for p in ('CI','CYINIT','DI','S','O','CO'))
    body=[f'always @({params}) if(trace) $display("EDGE %0t %b %b %b %b %b %b",$time,{params});',
          'initial begin trace=1;']
    body+=make_drive(seq,base=0)
    body.append(f'#{edge(CYCLE)-seq[-1][0]}; $display("OBS exact %0t %b %b %b %b %b %b",$time,{params}); trace=0;')
    idx=len(seq)-1
    for n in range(1,idx+1):
        sub=seq[idx-n:]
        body+=['#2000;',*make_drive(sub[:1]),'#2000;',*make_drive(sub[1:]),f'#2000; $display("SUFFIX {n} %b %b",o,co);']
    body+=['#2000;']
    for _,*state in seq:
        body.append("#2000; {ci,cy,di,s}=10'b"+''.join(state)+';')
    body.append('#2000; $display("SPACED %b %b",o,co); $display("MICRO_END"); $finish;end')
    wires='reg trace; wire [3:2] unused; wire [21:20] low;'
    o='o'
    if shape[2]=='1':
        wires+=' assign o={unused,low};';o='{unused,low}'
    return compose(TARGET,'\n'.join(body),di="{3'b0,di[0]}" if shape[0]=='1' else 'di',s="{2'b0,s[1],s[0]}" if shape[1]=='1' else 's',o=o,extra=wires,cy="1'b0")
def seq_from(full):
    tap,raw=get_record(full,ID,CYCLE)
    assert tap['cell']==TARGET
    seq=compressed(raw,(1,2,3,4))
    assert all(v[2]=='0' and v[3][:3]=='000' and v[4][:2]=='00' for v in seq)
    assert golden(raw[-1][1:5])==['0111','0100','0011'] and raw[-1][-2]=='0101'
    return seq,raw
def check(out,full,kinds):
    out.mkdir()
    seq,raw=seq_from(full)
    dump(out/'events.json',raw);dump(out/'pins.json',seq)
    header,cell=getcell(TARGET)
    sdf=header+'\n'+cell+'\n)\n'
    assert sdf.count('(IOPATH')==6 and sdf.count('(PATHPULSE (50.0))')==1
    stamp(out,[Path(__file__),P/'observe.py',P/'case_tools.py',OLD/'recheck/timing/micro.py',full/MODE/'nodes.txt',full/'nodes.json',MODELS/'post_time_fast.sdf',MODELS/'post_time.v'])
    rows=[]
    for name in kinds:
        shape,mode,*opt=name.split('_')
        text=sdf
        if 'pp20' in opt:text=text.replace('(PATHPULSE (50.0))','(PATHPULSE (20.0))')
        if 'pp0' in opt:text=text.replace('(PATHPULSE (50.0))','(PATHPULSE (0.0))')
        if 'rev' in opt:
            items=text.splitlines();ids=[i for i,s in enumerate(items) if '(IOPATH' in s]
            cells=[items[i] for i in ids][::-1]
            for i,s in zip(ids,cells):items[i]=s
            text='\n'.join(items)+'\n'
        sim=tested(out,name,mode,source(shape,seq),text)
        # Compare the complete original window except initial settling after first drive.
        a=[(int(t),ci,cy,di,s,o,co) for _,t,ci,cy,di,s,o,co in [l.split() for l in sim.splitlines() if l.startswith('EDGE ')]]
        base=seq[0]
        settled=[e for e in a if e[0]<seq[1][0]][-1]
        assert settled[1:]==(*base[1:],*raw[0][-2:]),(name,settled,base)
        a=[(base[0],*settled[1:])]+[e for e in a if e[0]>=seq[1][0]]
        b=[(t,*v[:4],*v[-2:]) for t,*v in raw]
        exact=[line.split() for line in sim.splitlines() if line.startswith('OBS ')][0]
        init,final=exact[-2:]
        suffix=[(int(n),o,co) for _,n,o,co in [l.split() for l in sim.splitlines() if l.startswith('SUFFIX ')]]
        assert len(suffix)==len(seq)-1
        spaced=next(line.split()[1] for line in sim.splitlines() if line.startswith('SPACED '))
        matches=[]
        for bit in range(1,7):
            m=compressed(a,(bit,))==compressed(b,(bit,))
            matches.append(m)
        wrong=[n for n,o,co in suffix if o=='0101']
        rows.append([name,init,final,spaced,len(seq)-1,str(wrong),str([n for n,o,co in suffix if 'x' in o.lower()]),all(matches[:4]),matches[4],matches[5]])
        print(rows[-1])
        dump(out/name/'edges.json',dict(suffix=suffix,events=a,whole=b))
    table(out/'summary.csv','case O CO O_spaced count suffixes_wrong_0101 suffixes_X exactly_same_input_edges exactly_same_O_edges exactly_same_CO_edges',rows)
if __name__=='__main__':check(P/sys.argv[2],P/sys.argv[1],sys.argv[3:] or ['111_paired','110_paired','001_paired','000_paired','111_ug900','111_two','111_paired_pp0','111_paired_rev'])
