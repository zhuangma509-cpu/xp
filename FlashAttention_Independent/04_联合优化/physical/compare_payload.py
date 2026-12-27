"""Audit completed runs, retaining every payload mismatch instead of stopping on the first."""
import argparse,csv,hashlib,json,re
from pathlib import Path
from xrun import stamp

def words(line):
    val=line.split()[-1]
    assert len(val)==32
    return [val[28-4*j:32-4*j].lower() for j in range(8)]

def report(src,mode,out):
    out.mkdir(parents=True)
    dut=src/mode
    files=[Path(__file__),src/'expected.mem',src/'config.json',src/'expected_bus.txt',src/'rtl/samples.txt',
          dut/'bus.txt',dut/'samples.txt',dut/'output.mem',dut/'simulate.log',dut/'result.json']
    stamp(out,files)
    cfg=json.loads((src/'config.json').read_text())
    expected=(src/'expected_bus.txt').read_text().lower().splitlines()
    got=(dut/'bus.txt').read_text().lower().splitlines()
    bad=[]; controls=inputs=0; changed=[]
    for i,(a,b) in enumerate(zip(got,expected)):
        if a==b: continue
        if a.split()[:-1]!=b.split()[:-1]: controls+=1;continue
        seq,did,c,wr,_,addrs,value=b.split()
        if int(wr)==0: inputs+=1;continue
        address=int(addrs[-3:],16)&2047
        g=(address-1536)//8
        first=cfg['first']+2*cfg['order'].index(g)
        for lane,(act,exp) in enumerate(zip(words(a),words(b))):
            if act==exp: continue
            changed.append((int(seq),g*8+lane,act,exp))
            bad.append([i,int(seq),int(did),int(c),g,g//4,(g%4)*8+lane,lane,first,int(c)-first,
                exp,act,hex(int(act,16)^int(exp,16)) if not re.search('[xz]',act) else 'unknown'])
    with (out/'differences.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(('bus_index','seq','id','edge','group','row','column','lane','producer','wait','expected','actual','xor'))
        w.writerows(bad)
    read=lambda p:p.read_text().lower().split()
    aw=read(dut/'output.mem');ew=read(src/'expected.mem')
    plan=(src/'plan.txt').read_text().splitlines()[1:]
    committed=[i for i,l in enumerate(plan) if l.split()[1]=='0']
    diffs=[(committed[i//512],i%512,a,b) for i,(a,b) in enumerate(zip(aw,ew)) if a!=b]
    same_readback=diffs==changed and len(aw)==len(ew)
    rows=[l.lower().split() for l in (dut/'samples.txt').read_text().splitlines()]
    base=[l.lower().split() for l in (src/'rtl/samples.txt').read_text().splitlines()]
    def active(v): return v[:1]+v[2:8]+([] if v[7]=='00' else [v[8],v[9] if v[6]=='1' else v[10]])
    unstable=[n for n in range(1,len(rows),2) if active(rows[n])[1:]!=active(rows[n-1])[1:]]
    mismatches=[int(a[1]) for a,b in zip(rows,base) if active(a)!=active(b)]
    unknown=[int(a[1]) for a in rows if re.search('[xz]',''.join(active(a)))]
    result=dict(mode=mode,beats=len(got),expected_beats=len(expected),different_control_or_address=controls,
           different_read_payload=inputs,write_errors=len(bad),committed_words=len(aw),readback_errors=len(diffs),
           readback_equals_writes=same_readback,boundaries=len(rows),active_unknown_ps=unknown[:8],
           boundary_changes=unstable[:8],bad_samples_ps=mismatches[:18],
           output_sha256=hashlib.sha256(bytes.fromhex(''.join(aw))).hexdigest() if aw and not re.search('[xz]',''.join(aw)) else None)
    (out/'details.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('src',type=Path);p.add_argument('mode')
    p.add_argument('out',type=Path);a=p.parse_args()
    report(a.src.resolve(),a.mode,a.out.resolve())
