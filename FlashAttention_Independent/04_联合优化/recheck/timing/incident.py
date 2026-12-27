"""Extract pulse edges, combinational fixed-point checks, sequential windows and historical equality."""
import re, sys, json, csv, datetime, itertools
from pathlib import Path
from collections import defaultdict
from xrun import HERE, digest, stamp
from compare_payload import report
P=Path(__file__).resolve().parent
G=P/'g6probe'
OLD=HERE/'paired_monitor'
M=HERE.parent/'results/guard6/probe'
T=G/'slow-paired'
PIN=json.loads((G/'pins.json').read_text())['pins']
cases=[(220,2),(234,1),(251,3)]
def edge(c):return 539000+14000*c
def joined(lane,tag):return f'core/math[{lane}].unit/'+PIN[tag][0]
def sdf_blocks():
    text=(M/'post_time.sdf').read_text()
    chunks=text.split('\n(CELL ')
    table={b.split('(INSTANCE ',1)[1].split(')',1)[0].replace('\\',''):b for b in chunks[1:-1]}
    return chunks[0],table,chunks[-1]
def allpins():
    d=defaultdict(list)
    for ln in (T/'events.txt').open():
        t,l,k,*a=ln.lower().split()
        d[int(l),k].append((int(t),*a))
    return d
def window(d,c,l,k):
    start=edge(c-1); stop=edge(c)
    base=next(v for v in d[l,'@'+k] if v[0]==start)
    assert base is not None
    return [base]+[v for v in d[l,k] if start<v[0]<stop]
def carry(a):
    ci,cy,di,s=(int(x,2) for x in a[:4])
    carry=ci|cy
    o=co=0
    for i in range(4):
        sel=s>>i&1
        o|=(sel^carry)<<i
        carry=carry if sel else di>>i&1
        co|=carry<<i
    return f'{o:04b}',f'{co:04b}'
def lut(a):
    return str(1^(sum(int(x,2) for x in a[:-1])%2))
def compress(seq,cols):
    out=[]
    for x in seq:
        sample=tuple(x[j] for j in cols)
        if not out or out[-1][1:]!=sample: out.append((x[0],*sample))
    return out
def readpipe(path):
    items=[s.lower().split() for s in (path/'pipeline.txt').read_text().splitlines()]
    return {(a,int(b)):r for a,b,*r in items}
def snap(d,l,k,c):
    return next(v for v in d[l,'@'+k] if v[0]==edge(c))[1:]
def signed(x):
    return x-0x400000 if x>=0x200000 else x
def data_order(y,z):return f'{y:06x}->{z:06x}'
def emit_csv(out,name,cols,rows):
    with (out/(name+'.csv')).open('x') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(cols.split());w.writerows(rows)
def analyze(out):
    out.mkdir()
    print(datetime.datetime.now(),flush=True)
    old_dut=OLD/'slow-paired'
    compared=[]
    for new,old,names in [(G,OLD,['plan.txt','input.mem','sample.svh','expected.mem','expected_bus.txt']),(G/'rtl',OLD/'rtl',['bus.txt','output.mem','pipeline.txt','samples.txt']),(T,old_dut,['bus.txt','output.mem','pipeline.txt','samples.txt'])]:
        for name in names: compared.append((str((new/name).relative_to(P)),digest(new/name)==digest(old/name),digest(new/name),digest(old/name)))
    emit_csv(out,'identity','run same rerun_sha256 old_sha256',compared)
    print('identity',[(k,v) for k,v,*_ in compared])
    stamp(out,[Path(__file__),HERE/'compare_payload.py',M/'post_time.v',M/'post_time.sdf',T/'events.txt',T/'pipeline.txt',G/'rtl/pipeline.txt',G/'pins.json',OLD/'bench.sv',old_dut/'pipeline.txt',OLD/'rtl/pipeline.txt'])
    report(G,'slow-paired',out/'payload')
    _,sdf,top=sdf_blocks()
    d=allpins()
    ref,got=readpipe(G/'rtl'),readpipe(T)
    allpoints=defaultdict(int)
    wrong=[]
    for l in range(4):
        for t in range(162,324):
            for tag in ('last2','last3','last4','up2','up5','up1','low2','prev2'):
                v=snap(d,l,tag,t)
                carry_type=len(v)==6
                output=v[4][-2:] if tag=='last2' or tag=='prev2' else v[5][0]+v[4] if carry_type and tag!='up1' else v[4][-2:] if tag=='up1' else v[-1]
                try:
                    if carry_type:
                        o,co=carry(v)
                        exp=o[-2:] if tag in ['last2','prev2','up1'] else co[0]+o
                    else: exp=lut(v)
                except ValueError: allpoints[tag+'_unresolved']+=1;continue
                allpoints[tag]+=1
                if output!=exp: wrong.append([t,l,tag,' '.join(v),exp,output])
    emit_csv(out,'truth_errors','cycle lane tag ports truth observed',wrong)
    print('samples',dict(allpoints),'truth_errors',len(wrong),wrong[:15])
    (out/'counts.json').write_text(json.dumps(dict(allpoints),indent=2))
    checks=[];rows=[];junction=[];pins=[]
    for c,l in cases:
        base=edge(c)
        rv=ref[f'a{l}',c]
        gv=got[f'a{l}',c]
        assert rv[7]==gv[7] and rv[8]!=gv[8]
        u=int(rv[7],16);den=int(ref[f'd{l}',c][2],16)
        ua=int(rv[8],16);ug=int(gv[8],16)
        # Compute carry into bit 20 without assuming quotient bit or output high bits.
        sub=int((u>>21)==0)
        delta=den^((1<<22)-1 if sub else 0)
        # input bit 15-i of n comes from merge c<<11 issued before the 3 previous register cuts
        merge=int(ref[f'm{l}',c-3][4],16)
        n=merge<<11
        assert int(ref[f'm{l}',c-3][5],16)==den
        incoming=(n>>(15-9))&1
        y=((u&0x1fffff)<<1)+incoming+delta+sub
        assert (y&0x3fffff)==ua
        incoming10=(n>>(15-10))&1
        next_step=lambda rem:(((rem&0x1fffff)<<1)+incoming10+ (den if rem>>21 else -den)) & 0x3fffff
        assert next_step(ua)==int(rv[9],16) and next_step(ug)==int(gv[9],16)
        ci=((((u&0x7ffff)<<1)+incoming+(delta&0xfffff)+sub)>>20)
        di=(u>>19)&1
        s=((u<<1)^delta)>>20&3
        last=snap(d,l,'last2',c)
        up=snap(d,l,'up2',c)
        a=snap(d,l,'last3',c);b=snap(d,l,'last4',c)
        obs=last[4][-2:]
        truth=carry(last)[0][-2:]
        assert int(obs,2)==ug>>20
        ffs=[snap(d,l,'ff'+str(i),c)[3] for i in range(21,-1,-1)]
        qnext=[snap(d,l,'ff'+str(i),c+1)[4] for i in range(21,-1,-1)]
        cap=int(''.join(ffs),2); q=int(''.join(qnext),2)
        assert q==cap==int(gv[9],16)==int(got[f'r{l}',c+1][3],16)
        srl=snap(d,l,'srl',c)
        assert int(srl[2])==1-(ug>>21)
        own=[last[0]==str(ci),last[2]==f'{di:04b}',last[3]==f'{s:04b}',up[-1][0]==str(ci),lut(a)==a[-1],lut(b)==b[-1]]
        print('site',c,l,'origin',rv[7:10],gv[7:10], 'expected',ci,di,s,'pins',last,'up',up,'LUTs',a,b,'checks',own,flush=True)
        rows.append([c,l,base,rv[7],f'{den:06x}',ci,di,f'{s:04b}',*last[:4],up[-1][0],a[-1],b[-1],truth,obs,rv[8],gv[8],rv[9],gv[9],f'{cap:06x}',f'{q:06x}',srl[2]])
        for tag in ('last2','up2','last3','last4','up5','prev2','low2','r8','r9','last1','up1','srl'):
            for item in window(d,c,l,tag):
                true='-'
                if len(item)==7: true=' '.join(carry(item[1:]))
                if tag in ('last3','last4','last1'): true=lut(item[1:])
                pins.append([c,l,tag,item[0],item[0]-base,' '.join(item[1:]),true])
        for tag in ['ff'+str(i) for i in range(22)]+['srl']:
            data=3 if tag=='srl' else 4
            toggles=compress(d[l,tag],[data])
            prev=max([v[0] for v in toggles if v[0]<base],default=2800000)
            follow=min([v[0] for v in toggles if v[0]>=base],default=5070000)
            times=re.findall(r'\(SETUPHOLD \((?:pos|neg)edge D\) \(posedge C(?:LK)?\) \(([^)]+)\) \(([^)]+)\)\)',sdf[joined(l,tag)])
            assert len(times)==2
            setup,hold=(max(float(z[j].split(':')[-1]) for z in times) for j in [0,1])
            v=snap(d,l,tag,c)
            cq=compress(d[l,tag],[data+1])
            e=min([t-base for t,u0 in cq if base<=t<base+14000],default='-')
            checks.append([c,l,tag,prev,base,follow,setup,hold,base-prev-setup,follow-base-hold,v[data-1],e])
        for a,k,b,n,arc in [('up2',6,'last2',1,'CI'),('last3',3,'last2',4,'S[1]'),('last4',4,'last2',4,'S[0]'),('up5',5,'last2',3,'DI[0]')]:
            # independently compare final transitions on the original four driving links
            def bit_events(tag,idx,which):
                vals=[(v[0],v[idx][which]) for v in window(d,c,l,tag)]
                return compress(vals,[1])
            x,y=bit_events(a,k,0 if a in ('up2','up5') else -1),bit_events(b,n,-2 if arc=='S[1]' else -1)
            match=re.search(' '+re.escape(joined(l,b)+'/'+arc)+' '+r'\(([^)]+)\)',top.replace('\\',''))
            delay=float(match[1].split(':')[-1])
            pred=[(t+round(delay),v) for t,v in x[1:]]
            junction.append([c,l,arc,delay,x,y,int(pred==y[1:]),y[-1][0]-x[-1][0] if min(len(x),len(y))>1 else ''])
    emit_csv(out,'sites','cycle lane clk_ps trial8 D7 ci_ref di_ref S_ref CI CYINIT DI S up_CO3 S1_LUT S0_LUT O1_0_truth O1_0_observed trial9_ref trial9_gate trial10_ref trial10_gate FDRE_D FDRE_Q_next SRL_D',rows)
    emit_csv(out,'events','cycle lane tag ps relative_ps ports ideal_immediate',pins)
    emit_csv(out,'capture','cycle lane register previous_D_ps clock_ps next_D_ps setup_ps hold_ps before_minus_setup_ps after_minus_hold_ps D clk_to_Q_change_ps',checks)
    emit_csv(out,'links','cycle lane input sdf_ps src_edges dst_edges edges_match_rounded last_delay_ps',junction)
    print('minimum margins',min(x[8] for x in checks),min(x[9] for x in checks),'links',sum(x[-2] for x in junction),len(junction))
    print(datetime.datetime.now())
if __name__=='__main__': analyze(P/sys.argv[1])
