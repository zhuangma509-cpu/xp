"""Read constants from RTL, build independent test vectors, inspect live physical PE products."""
import json,re,subprocess,sys,tempfile,random,struct
from pathlib import Path
from proof import R,G,H,rne,sha,wide

root=Path(__file__).resolve().parent
base={int(j):int(p) for j,p in re.findall(r"8'd(\d+): data = 16'd(\d+);",
                                         (R/'exact321/design/rtl/exp_rom_base2.v').read_text())}
assert len(base)==256

def b2(d):
    j=rne(94548*d,1<<24)
    return 0 if d>=1<<20 else rne(base[j%256],1<<(j>>8))

def alternate(name,coord,extra):
    source=(R/name/'design/rtl/opt_exp_lane.v').read_text()
    seg=[(0,0)]*256
    coeff=re.findall(r"8'd(\d+): segment\s*=\s*\{\d+'d(\d+),\d+'d(\d+)\};",source)
    assert len(coeff)>160
    for j,c,b in coeff:seg[int(j)]=(int(c),int(b))
    cc={int(i):int(c) for i,c in re.findall(r"\d+'d(\d+): correction\s*=\s*\d+'d(\d+);",source)}
    width=12-(len(cc).bit_length()-1)
    assert len(cc)==1<<(12-width)
    assert seg[0][0]==32768<<extra and all(seg[j][0]-seg[j+1][0]==seg[j][1] for j in range(255))
    def lane(d):
        if d>=1<<20:return 0
        c,b=seg[d>>12]
        r=d&4095
        f=(r>>(12-coord))+cc[r>>width]
        return rne((c<<coord)-b*f,1<<(coord+extra))
    return lane

curve=alternate('tiny',10,0)
fine=alternate('fine',12,4)
lanes={'wide':wide,'base2':b2,'u10':b2,'curve10':curve,'curve10_u10':curve,'fine':fine,'fine_u10':fine}

def inputs():
    yield [0]*1024+[G]*256+[0]*256
    v=[0]*512
    for i in range(32):
        # Tie and tie-neighbour sums, with the contribution split across blocks.
        total=16*(i+1)+8+(i%3-1)
        v[i]=total//3;v[i+256]=total-v[i]
    yield [0]*1024+v
    yield [G]*1536
    r=random.Random(77315)
    yield [r.randrange(257) for _ in range(1024)]+[r.randrange(H) for _ in range(512)]
    yield [r.randrange(H) for _ in range(1536)]
    raw=(R.parent/'numeric/results/witness/qkv.u16be').read_bytes()
    for d in range(10):yield list(struct.unpack_from('>1536H',raw,d*3072))
    # Only K0 is below the peak, by exactly one QK count. True targets 0 and 1.
    # Both retain the same wide numerator 524288 and denominator 1048559.
    q=[1]+[0]*31
    for position in [0,1]:
        v=[0]*512
        v[32*position:32*(position+1)]=[8]*32
        yield q*16+[0]*32+q*15+v

def pred(vectors,mode,default=False,fix=False):
    out=[];pw=[]
    f=(lambda x:32768) if default else lanes[mode]
    for i in range(16):
        sc=[sum(vectors[32*i+u]*vectors[512+32*j+u] for u in range(32)) for j in range(16)]
        m=max(sc);o=max(sc[:8])
        if default:assert min(sc)==m
        p=[f((m if j>=8 else o)-s) for j,s in enumerate(sc)]
        pw.extend(p)
        a=f(m-o)
        if mode=='wide':
            a+=a>>15
            d=sum(p[8:])+rne(sum(p[:8])*a,H)
        else:d=2*sum(p[8:])+rne(sum(p[:8])*a,16384)
        for j in range(32):
            v=[vectors[1024+32*k+j] for k in range(16)]
            u0,u1=[sum(p[k]*v[k] for k in range(t,t+8)) for t in [0,8]]
            if mode=='wide':
                n=2048*(rne(u1,2048)+rne(rne(u0,2048)*a,H))
            elif mode.endswith('u10'):
                n=2048*(rne(u1,1024)+rne(a*rne(u0,1024),32768))
            else:n=2*(u1+rne(a*u0,32768))
            y=rne(sum(v),16) if fix and min(sc)==m else min(G,rne(n,d))
            out.append(y)
    return out,pw

def run(name,default=False,fix=False):
    rootdesign=R/name/'design'
    meta=json.loads((rootdesign.parent/'config.json').read_text())
    design=meta['recipe']; mode=design['mode'].removesuffix('_eq')
    fix=fix or design['mode']=='wide_eq'
    assert mode in lanes
    sources=[rootdesign/f for f in (rootdesign/'synth.f').read_text().splitlines()]
    assert len(sources)==9 and all(sha(p)==meta['sha256'][str(p.relative_to(rootdesign))] for p in sources)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        d=Path(tmp)
        vectors=list(inputs())[:1 if default else None]
        for idx,vals in enumerate(vectors):
            out,weights=pred(vals,mode,default,fix)
            if idx==0:assert out[0] == (21845 if default else 32767 if mode=='wide' and not fix else 32768)
            if idx in [15,16] and mode=='wide':assert out==[1]*512
            (d/f'f{idx}.hex').write_text(''.join(f'{v:04x}\n' for v in vals+out+weights))
        pair=int(design['layout']=='pair')
        cmd=['iverilog','-g2012','-s','inspect',f'-Pinspect.PAIR={pair}','-o',d/'test']
        if default:cmd.append('-DUSE_DEFAULT')
        print(name,'default (intentional negative)' if default else 'EXP_MODE=1',design['mode'],flush=True)
        subprocess.run(cmd+sources+[root/'monitor.sv'],cwd=d,check=True)
        subprocess.run(['vvp','-N',d/'test','+PATH=f',f'+FRAMES={len(vectors)}',
                        f'+EXPECT={meta["cycles"]}'],cwd=d,check=True,timeout=45)
if __name__=='__main__':
    for name in sys.argv[1:] or ['eco','eco4','exact321','small','exact325','eq','eq4','eq6',
            'guard','guard4','guard6','slim','test320','eco6','curve','tiny','recip321','pair325','small4','rapid','exact320','wide320']:
        fused=name.startswith('+')
        run(name.lstrip('+'),fix=fused)
        if name=='eco':run(name,True)
