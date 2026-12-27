"""Cross-check the plain Verilog grids on the exact three vendor CELLs, after settling."""
from matrix import *
from calibrate import sdf_copy
def main(out):
    out.mkdir()
    files=[Path(__file__),P/'matrix.py',P/'micro.py',P/'calibrate.py',P/'actual/cells.sdf',P/'actual/micro.v']
    scenarios=[('paired','normal','max',323,403),('ug900','normal','max',323,403),('paired','normal','min',260,306),('paired','CI0_last','max',219,403)]
    results=[]
    vals=P/'five_check/paired_323_403/params.txt'
    files.append(vals)
    template=variant('111')
    source=[template[:template.index('module cord2;')].replace('#5100000;','#120000000;')]
    for c,l in cases:
        name=f'module cord{l};'
        source.append(name+template.split(name)[1].split('always')[0])
        source.append('integer a,b,c,d,f; initial begin #150000;')
        if l==2:
            source.append(f'f=$fopen("{vals}","r");')
            source.append('''while($fscanf(f,"%d %d %d %d",a,b,c,d)==4) begin
      di=0;ci=0;s=2; #1500;
      if(o[1:0]!==2'b10) $display("BAD_INIT 2 %0d %0d %0d %0d",a,b,c,d);
      s[1]=0; #(a); s[1]=1; #(b); ci=1; #(c); s[0]=1; #(d); ci=0; #1500;
      $display("POINT 2 %0d %0d %0d %0d %b",a,b,c,d,o[1:0]);
    end''')
        else:
            source.append(f'''for(a=1;a<=100;a=a+1) for(b=1;b<=120;b=b+1) begin
      di=1;ci=0;s=3; #1500;
      if(o[1:0]!==2'b11) $display("BAD_INIT {l} %0d %0d",a,b);
      s[1]=0; #(a); s[1]=1; #(b); ci=1; #1500;
      $display("POINT {l} %0d %0d %b",a,b,o[1:0]);
    end''')
        source.append('end\nendmodule')
    v=out/'fixture.v';v.write_text('\n'.join(source)+'\n')
    files.append(v)
    for mode,order,field,ci,s in scenarios:
        tag='_'.join([mode,order,field])
        sdf=out/(tag+'.sdf');sdf.write_text(sdf_copy(order));files.append(sdf)
        sim=trial(out/tag,mode,'micro',v,sdf,field=field)
        points=defaultdict(dict)
        for line in sim.splitlines():
            if line.startswith('POINT '):
                _,l,*params,o=line.split()
                points[int(l)][tuple(map(int,params))]=o
        assert 'BAD_INIT ' not in sim
        for c,l in cases:
            d=points[l];count=len(d)
            ex='11' if l==2 else '00'
            assert count==(21997 if l==2 else 12000)
            bad={p for p,y in d.items() if y!=ex}
            if l==2:
                pred={(a,b,h,d0) for a,b,h,d0 in d if a+b<s-ci and h+d0<ci and d0<=s-ci}
                ref=P/f'five_check/{mode}_{ci}_{s}/xsim.log'
            else:
                delay=66 if field=='max' and order=='normal' else (35 if field=='min' else 178)
                pred={(a,b) for a,b in d if a+b<delay}
                ref=P/f'minimal_run/{mode}_native/xsim.log' if field=='max' and order=='normal' else None
            diff=None
            if ref:
                files.append(ref)
                compared={tuple(map(int,t[1:-3])):t[-2][-2:] for ln in ref.open() if ln.startswith('RESULT ') for t in [ln.split()]}
                assert set(compared)==set(d)
                diff=sum(compared[p]!=y for p,y in d.items())
            r=dict(mode=mode,order=order,field=field,cycle=c,lane=l,points=count,wrong=len(bad),x=sum('x' in o for o in d.values()),prediction_diff=len(pred^bad),plain_diff=diff)
            print(r,flush=True);results.append(r)
            (out/'results.json').write_text(json.dumps(results,indent=2))
    stamp(out,files)
    print(datetime.datetime.now())
if __name__=='__main__':main(P/sys.argv[1])
