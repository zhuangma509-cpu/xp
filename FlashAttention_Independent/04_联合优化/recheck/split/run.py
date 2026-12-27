"""Split-D RTL run. Import shared runner read-only. Change only candidate timing
expectations, QKV traversal and private producer probe in the generated bench.
Never edit the course TB. Run from split with fpga/env.sh loaded and python3 -B.
"""
from pathlib import Path
import sys, json, argparse
from model import compute
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parents[1]/'control'))
import bench
old=bench.mkbench
def adapt(dest,first,order):
    w=old(dest,first,order)
    f=dest/'bench.sv'
    s=f.read_text()
    a=s.index('            case(n/32)')
    z=s.index('    endfunction',a)
    s=s[:a]+'''            if (n>=192) read_block=-1;
            else if(n>=128) read_block=4+((n-128)/8)%2;
            else case((n/16)%4)
                0:read_block=0; 1:read_block=2; 2:read_block=3; 3:read_block=1;
            endcase
'''+s[z:]
    a=s.index('                    off=(blockno%2)')
    z=s.index('                end',a)
    s=s[:a]+'''                    off=256*(blockno%2)+(r/64)*16+r%16;
                    if(m==2) off=256*(blockno%2)+32*(r%8)+8*((r-128)/16);
'''+s[z:]
    f.write_text(s.replace('Enhanced fixed-read BASE2','Enhanced split-D Wide equal-corrected'))
    f=dest/'probe.sv'
    s=f.read_text().replace('bench.dut.wr','bench.dut.offer')
    # The internal producer only emits a packet number. Check every lane
    # before storage or bypass, then check the effective address at retirement.
    s=s.replace('bench.dut.offset>=512 || bench.dut.offset[2:0]!=0','bench.dut.base!==bench.o[10:0]')
    s=s.replace('                seen[bench.dut.incoming]=1;', '''                for(integer lane=0;lane<8;lane=lane+1)
                    if(bench.dut.wd[16*lane+:16]!==bench.expword[8*bench.dut.incoming+lane])
                        $fatal(1,"id %0d c %0d packet %0d lane %0d payload %h expected %h",bench.id,c,bench.dut.incoming,lane,bench.dut.wd[16*lane+:16],bench.expword[8*bench.dut.incoming+lane]);
                seen[bench.dut.incoming]=1;''')
    extra=R/'window.svh'
    if dest.name in ['full','stress','directed','sweep']:s=s.replace('endmodule',extra.read_text()+'\nendmodule')
    if dest.parent.name=='exact':
        f0=dest/'bench.sv'
        f0.write_text(f0.read_text().replace('split-D Wide equal-corrected','split-D BASE2'))
        s=s.replace('../../../oracle.mem','../../../oracle_exact.mem').replace('{`C.a,`C.sum','{1\'b0,`C.a,`C.sum')
    f.write_text(s)
    return w
bench.mkbench=adapt
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('kind',choices=['smoke','full','teacher','stress'])
    ap.add_argument('-j',type=int,default=3)
    args=ap.parse_args()
    o,tr=compute(backend=10 if args.name=='guard' else 7)
    mode='base2' if args.name=='exact' else 'wide_eq'
    if mode=='base2':
        orig=bench.run
        def no_override(work,cmd,*a,**kw):
            # Explicit default check. The teacher TB is unmodified.
            cmd=[x for x in cmd if x!='-DFA_EXP_MODE=1']
            return orig(work,cmd,*a,**kw)
        bench.run=no_override
    d=R/args.name
    config=dict(name=args.name,mode=mode,first=o['first_offer'],cycles=o['cycles'],order=o['order'],
                sha256=bench.mark(d/'design'))
    f=d/'config.json'
    if f.exists():assert json.loads(f.read_text())==config
    else: f.write_text(json.dumps(config,indent=2)+'\n')
    bench.test(args.name,mode,o['first_offer'],args.kind,o['order'],args.j,R)
