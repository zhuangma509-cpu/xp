"""Specialize the fixed-read course design. Never edits an input file."""
import argparse
from pathlib import Path
from hashlib import sha256

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]/'common/baseline/fa350'


def once(s, a, b):
    if s.count(a) != 1:
        raise ValueError(f'Expected exactly one instance of {a!r}')
    return s.replace(a, b)


def fixed(s):
    # vpolicy=0, prune=0, shortcut=0 fixed by the public top.
    s = once(s, 'reg [15:0] loaded,requested;', 'reg [15:0] loaded;')
    s = s[:s.index(' wire [15:0] need_v=')] + """ // Fixed dense mode only. Count successful requests and keep response draining.
 wire more_reads=reads<8'd192;
""" + s[s.index(' wire [2:0] block_id='):]
    s = once(s, 'reads>=160?{1\'b1,reads[2:0],reads[4:3]}:reads>=128?{vrow,reads[1:0]}:',
             "reads>=8'd160 ? {1'b1,reads[2:0],reads[4:3]}:reads[7]?reads[5:0]:")
    s = once(s, '(|need_v || rsp_valid)', '(more_reads || rsp_valid)')
    s = once(s, '(reads<128 || |need_v)', 'more_reads')
    s = s[:s.index(' always @(posedge clk) begin\n    if(!run) requested<=0;')] + s[s.index(' assign wr=run'):]
    return once(s, ': (&have_rows);', ": (returned>=8'd160);")


def pipe(s):
    # Keep P and alpha on the original valid edge. Latch the exact 35-bit product.
    # dval is the same-cycle reference for simulations and has no synthesized load.
    line = next(l for l in s.splitlines() if l.startswith(' wire [20:0] dval='))
    rhs = line.split('=',1)[1].replace('sum','dnew').replace('ds[','dprod[')
    s = once(s, line, f"""`ifndef SYNTHESIS
{line}
`endif
 reg d_pending;
 reg [3:0] dtag;
 reg [34:0] dprod;
 reg [18:0] dnew;
 wire [20:0] dcommit={rhs}
 always @(posedge clk) begin
   d_pending<=run && sv && sk;
   dtag<={{sq,sr}};
   dprod<=ds;
   dnew<=sum;
   if(run && d_pending) denom[dtag[3]][dtag[2:0]*21+:21]<=dcommit;
 end""")
    return once(s, 'if(sk) begin alpha[{sq,sr}]<=a; denom[sq][sr*21+:21]<=dval; end',
                'if(sk) alpha[{sq,sr}]<=a;')


def direct(s,t):
    # Export the existing six-bit result index, eliminating an add/subtract round trip.
    # Keep internal byte-address outputs available to simulation monitors.
    s = once(s, 'output wire [87:0] addr,', 'output wire [5:0] commit_idx,output wire [87:0] addr,')
    s = once(s, ' wire [5:0] target;', """ wire [5:0] target;
 assign commit_idx={target[5],target[2:0],target[4:3]};""")
    t = once(t, 'wire [5:0] incoming=offset[8:3];','wire [5:0] incoming;')
    t = once(t, '.addr(addr),.wd(wd),', '.commit_idx(incoming),.addr(addr),.wd(wd),')
    return s,t


def fixed_ce(s):
    # The final target cannot arrive before the last V response. The course
    # interface has no ready input and the top ties allow to one. Assert the
    # stronger invariant that *all* writes follow response draining.
    s = once(s, ''' reg pipe_valid, queued;
 reg [133:0] pending_write;
 wire valid_out=queued || pipe_valid;''', ''' reg pipe_valid;
 wire valid_out=pipe_valid;''')
    s = once(s, 'wire ce=!pipe_valid || !queued || wr;', "wire ce=1'b1;")
    start=s.index(' // If a new write is blocked')
    end=s.index(' for(j=0;j<LANES;j=j+1) begin:math',start)
    return s[:start]+""" // No write backpressure at the fixed course interface.
 assign wd=packdata;
 assign target=dst;
`ifndef SYNTHESIS
 always @(posedge clk) if(run && pipe_valid) begin
   if({allow,reads,rsp_valid,wr}!=={1'b1,8'd192,1'b0,1'b1})
     $fatal(1,"static CE violated, allow=%b reads=%d response=%b wr=%b",allow,reads,rsp_valid,wr);
 end
`endif
"""+s[end:]


def build(src,out,v_fixed=False,d_pipe=False,direct_idx=False,fixed_ce_en=False):
    manifest = (src/'synth.f').read_text().splitlines()
    if manifest != (BASE/'synth.f').read_text().splitlines():
        raise ValueError('Expected nine course sources in the frozen order')
    files = {n:(src/n).read_bytes().decode() for n in ['synth.f','design.xdc']+manifest}
    core,top = 'rtl/direct4.sv','rtl/course381.sv'
    if v_fixed:
        if ".vpolicy(2'd0)" not in files[top]:
            raise ValueError('Requires fixed V policy')
        files[core] = fixed(files[core])
    if d_pipe:
        files[core] = pipe(files[core])
    if direct_idx:
        files[core],files[top] = direct(files[core],files[top])
    if fixed_ce_en:
        if ".allow(1'b1)" not in files[top]:
            raise ValueError('Requires constant internal grant')
        files[core] = fixed_ce(files[core])
    out.mkdir(exist_ok=False,parents=True)
    (out/'rtl').mkdir()
    hashes = ''
    for name,data in files.items():
        (out/name).write_text(data)
        hashes += sha256(data.encode()).hexdigest()+'  '+name+'\n'
    (out/'physical.sha256').write_text(hashes)
    print(out,'manifest',sha256(hashes.encode()).hexdigest())


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--src',type=Path,default=BASE)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--v-fixed',action='store_true')
    p.add_argument('--d-pipe',action='store_true')
    p.add_argument('--direct-idx',action='store_true')
    p.add_argument('--fixed-ce',action='store_true',dest='fixed_ce_en')
    build(**vars(p.parse_args()))
