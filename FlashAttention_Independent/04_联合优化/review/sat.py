"""Generate combinational contracts from the actual divisor-step and equal_fix RTL."""
import collections,json,re,subprocess,tempfile
from pathlib import Path
from proof import R,sha,rne,G
HERE=Path(__file__).resolve().parent
def check(label,body,expect=True):
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        f=Path(tmp)/'lemma.sv'; f.write_text(body)
        cmd=['yosys','-Q','-T','-p','read_verilog -formal -sv lemma.sv; prep -top lemma -flatten; sat -verify -prove-asserts -set-def-inputs -show-inputs']
        p=subprocess.run(cmd,cwd=tmp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=45,text=True)
        ok='SAT proof finished - no model found: SUCCESS!' in p.stdout
        if expect:
            assert p.returncode==0 and ok,p.stdout[-1100:]
        else:
            assert p.returncode!=0 and 'proof did fail' in p.stdout,p.stdout[-1100:]
        print(label,'PROVEN' if ok else 'MUTANT REJECTED',sha(f),flush=True)

def divide(path):
    text=path.read_text()
    first=text[text.index('wire sub='):text.index('if(PIPE_END')]
    end=text[text.index('wire sub_last='):text.index('endmodule')]
    lines=first+'\n'+end
    for signal,label in [('residue','rs'),('den','d'),('bits','b'),('overflow','ov')]:
        lines=re.sub(signal+r'\[(i|16)\]',label,lines)
    guard='full_tie' in lines
    special='near_tie' if guard else "1'b0"
    # d > 0, arbitrary true remainder rem in [0,d), and either equivalent sign.
    # The guard expression sees the same unconstrained residual without an incoming bit.
    sign=int(re.search(r'wire \[(\d+):0\] residue',text)[1])
    assert sign in (20,21)
    assert ("assign residue[0]={1'b0,n[35:16]};" if sign==20 else "assign residue[0]={2'd0,n[35:16]};") in text
    assert f'wire [{sign}:0] next_r=' in text
    assert f'wire [{sign}:0] guard_r=' in text
    # Narrow only the harness connections. The tokenized DUT expressions are inserted last.
    lemma=f"""
module lemma(input [20:0] d, rem, input [15:0] b, input neg, ov, output [15:0] y);
wire [21:0] rs={{1'b0,rem}} - (neg?{{1'b0,d}}:22'b0);
EXTRACTED_DUT
wire [22:0] trial=2*{{2'b0,rem}}+b[15];
wire [22:0] div={{2'b0,d}};
wire [22:0] step=trial-div;
wire [22:0] twice=2*{{2'b0,rem}};
wire [22:0] g=twice-div;
wire [22:0] recover={{next_r[21],next_r}} + (next_r[21]?div:0);
wire near_tie=(d==21'd1048560 && twice+8192>=div && twice<div+8192);
wire increment={special} ? b[0] : (twice>div || (twice==div && b[0]));
wire [16:0] rounded_ref={{1'b0,b}}+increment;
always @* begin
  if (d!=0 && rem<d) begin
    assert({{next_r[21],next_r}}==step);
    assert(next_b=={{b[14:0],(trial>=div)}});
    assert(recover<div);
    assert(recover==trial-(trial>=div ? div : 0));
    assert({{guard_r[21],guard_r}}==g);
    assert(up==increment);
    assert(y==(ov || rounded_ref>65535 ? 16'd65535 : rounded_ref[15:0]));
  end
  if(ov) assert(y==16'd65535);
end
endmodule
"""

    if sign==20:
        lemma=lemma.replace("wire [21:0] rs={1'b0,rem} - (neg?{1'b0,d}:22'b0);",
                            "wire [20:0] rs=rem - (neg?d:21'b0);")
        lemma=lemma.replace('next_r[21]','next_r[20]').replace('guard_r[21]','guard_r[20]')
        for label in ['next_r','guard_r']:
            lemma=lemma.replace('{'+label+'[20],'+label+'}','{'+label+'[20],'+label+'[20],'+label+'}')
    return lemma.replace('EXTRACTED_DUT',lines)

def pre(path):
    src=path.read_text()
    return src[src.index('module equal_fix'):]+"""
module lemma(input [99:0] c,input [20:0] d);
  wire [139:0] u;
  wire [20:0] den;
  equal_fix dut(c,d,u,den);
  wire is_equal=(d==1048560);
  always @* assert(den==(is_equal?1048576:d));
  for(genvar i=0;i<4;i++)begin
    wire [25:0] x={1'b0,c[25*i+:25]};
    wire [25:0] total=x+(x>>16)+16;
    always @* if(x<=33553408)
      assert(u[35*i+:35]==(is_equal ? {total[24:5],15'b0} : {x[24:0],10'b0}));
  end
endmodule
"""
def groups():
    bucket=collections.defaultdict(list)
    for path in sorted(R.glob('*/config.json')):
        meta=json.loads(path.read_text())['recipe']
        if 'nr' not in meta.get('mem','').split(','):continue
        rtl=path.parent/'design/rtl'
        div=rtl/'div.sv'
        step=re.search("PIPE_END=16'h([0-9a-f]+)",div.read_text())[1]
        t=int(step,16)
        assert (t>>15)==1 and t.bit_count()==int(meta['stages'])
        key=divide(div)
        bucket[key].append(path.parent.name)
        if 'module equal_fix' in (rtl/'direct4.sv').read_text():
            bucket[pre(rtl/'direct4.sv')].append(path.parent.name)
    for body,names in bucket.items():
        print(' '.join(names))
        if 'equal_fix' in body:
            check('PRE_ADAPTER',body)
        else:
            nr='NR_GUARD' if 'full_tie' in body else 'NR_RNE'
            small='wire [20:0] rs=' in body
            sign=20 if small else 21
            if small:
                check(nr+'_21_WIDER_DOMAIN',body,False)
                body=body.replace('d!=0 &&','d!=0 && d<=1048576 &&')
            check(nr+'_'+str(sign+1),body)
            mutant=body.replace(f'~next_r[{sign}]',f'next_r[{sign}]')
            assert mutant!=body
            check('INVERT_NEW_BIT',mutant,False)
    # On the reachable equal-score subdomain, leakage before division is
    # delta in [-2048,+2048]. Adding 32 to S changes the quotient by two.
    near_max=0;outside_min=1<<30
    for s in range(32,64):
        for e in range(-2048,2049):
            q,r=divmod(G*s+e,16*G)
            w=2*r-16*G
            near=-8192<=w<8192
            if near:near_max=max(near_max,abs(w))
            else:outside_min=min(outside_min,abs(w))
            assert near==(s%16==8)
            assert (q+q%2 if near else rne(G*s+e,16*G))==rne(s,16)
    print('guard half-distance max',near_max,'other min',outside_min)

if __name__=='__main__':groups()
