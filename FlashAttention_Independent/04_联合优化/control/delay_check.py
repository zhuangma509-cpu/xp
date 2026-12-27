"""Keep invalid SDF runs separate. Count bus corruption even when the simulator exits normally."""
from pathlib import Path
from audit import P,T,txt,save,sha
from collections import Counter
import csv,json,re
def word(x,n):
    return x[-4*n-4:len(x)-4*n].lower()
def active(path):
    ret=[]
    for i,ln in enumerate(txt(path).lower().splitlines()):
        tag,tm,rst,start,busy,done,wr,en,addr,wd,rd=ln.split()
        assert tag==('b' if not i%2 else 'e')
        ret.append((int(tm),rst,start,busy,done,wr,en,addr if en!='00' else '',(wd if wr=='1' else rd) if en!='00' else ''))
    return ret
def check(r):
    m=r['mode'];d=P/r['record'];q=d.parent/'rtl'
    got=txt(d/'bus.txt').lower().splitlines()
    want=txt(q/'bus.txt').lower().splitlines()
    errors=[];mismatch=0;ports=0;bad=0
    for n,(a,b) in enumerate(zip(got,want)):
        a=a.split();b=b.split()
        if a!=b:mismatch+=1
        if a[:-1]!=b[:-1]:ports+=1
        if re.search('[xz]',''.join(a)):bad+=1
        if a[-1]==b[-1]:continue
        for lane in range(8):
            x=word(a[-1],lane);y=word(b[-1],lane)
            if x==y:continue
            f,id_,t,wr,en,addr=b[:6]
            org=((int(addr,16)>>(11*lane))&2047)
            i=org-1536
            errors.append(dict(name=r['name'],mode=m,beat=n,seq=f,id=id_,cycle=t,wr=wr,lane=lane,expected_addr=org,
                           row=i//32 if wr=='1' else '',col=i%32 if wr=='1' else '',expected=y,actual=x,
                           delta=int(x,16)-int(y,16) if not re.search('[xz]',x) else '',control_addr_ok=int(a[:-1]==b[:-1])))
    full=len(got)==len(want)
    boundary=active(d/'samples.txt');base=active(q/'samples.txt')
    changes=sum(x[1:]!=y[1:] for x,y in zip(boundary[::2],boundary[1::2]))
    ctrl_diff=sum(x[:8]!=y[:8] for x,y in zip(boundary,base))
    hist=Counter()
    if full:
        u=bytes.fromhex(txt(d/'output.mem'));v=bytes.fromhex(txt(q/'output.mem'))
        assert len(u)==len(v)
        for i in range(0,len(u),2):
            if u[i:i+2]!=v[i:i+2]:hist[i//2]=(v[i:i+2].hex(),u[i:i+2].hex())
        if not ports and not bad:
            index={s:i for i,s in enumerate(re.findall('(?m)^RESULT ([0-9]+) ',txt(q/'simulate.log')))}
            assert len(index)*1024==len(u)
            assert {index[e['seq']]*512+int(e['row'])*32+int(e['col']):(e['expected'],e['actual'])
                    for e in errors if e['wr']=='1' and e['seq'] in index}==dict(hist)
    sim=txt(d/'simulate.log')
    complete=len(re.findall('(?m)^RESULT ',sim));aborted=len(re.findall('(?m)^ABORT ',sim))
    if r['status']!='FAIL':assert full and not hist and not errors and not mismatch and not changes and not ctrl_diff
    return errors,dict(name=r['name'],mode=m,status=r['status'],done=complete,cut=aborted,beats=len(got),expected_beats=len(want),
            differing_beats=mismatch,bad_addresses_or_control=ports,unknown_beats=bad,mismatched_words=len(errors),
            readback_errors=len(hist) if full else '',samples=len(boundary),control_address_sample_diffs=ctrl_diff,
            within_pair_changes=changes,all_beats=int(full),bus_sha=sha(d/'bus.txt'),sim_log=str((d/'simulate.log').relative_to(P)))
if __name__=='__main__':
    wrong=[];counts=[]
    for row in csv.DictReader((T/'gate.csv').open()):
        e,c=check(row);counts.append(c);wrong.extend(e)
        print(*list(c.values())[:-2])
    save('gate_mismatches.csv',wrong);save('gate_traffic.csv',counts)
