"""Offline independent cross-check. Python 3.10+, iverilog and vvp on PATH."""
from pathlib import Path
import math, random, tempfile, csv, subprocess, re, sys

HERE = Path(__file__).resolve().parent
PKG = HERE.parent / '代码与实验材料' / 'FlashAttention_Code'
HDL = PKG / '01_Verilog_HDL' / 'main'
DATA = PKG / '03_Evidence' / 'main'
def locate(rel):
    return next(p / rel for p in (HDL, DATA, PKG/'02_Software'/'main') if (p / rel).is_file())

def cases():
    rng = random.Random(20261225)
    def rand(n):
        return [rng.randrange(n) for _ in range(512)]
    def first(vals):
        return [x for a in vals for x in [a]+[0]*31]
    yield 'provided', *([int(s,16) for s in locate('official/code/build/'+c+'.mem').read_text().split()] for c in 'qkv')
    z, full = [0]*512, [65535]*512
    yield 'zero',z,z,z
    yield 'max',full,full,full
    yield 'equal_scores',z,rand(65536),rand(65536)
    yield 'tie_even',z,z,[1]*256+[0]*256
    yield 'tie_odd',z,z,[1]*256+[2]*256
    yield 'swap_winner',first([256]*16),first([65535]*8+[0]*8),rand(65536)
    yield 'late_winner',first([256]*16),first([0]*8+[65535]*8),rand(65536)
    yield 'small_delta',first([256]*16),first([0]*7+[4]+[8]*8),[65535]*224+[0]*288
    yield 'threshold',first([256]*16),first([0,1,2047,2048,2049,4095,4096,4097]*2),rand(65536)
    for n in (64,256,512,65536):
        for i in range(3):
            yield f'rand_{n}_{i}',rand(n),rand(n),rand(n)

def reference(q,k,v,mode):
    # Regenerate exponent entries from analytic expressions. Use direct division.
    def weight(d):
        if mode=='lut':
            return round(32768*math.exp(-8*round(255*d/524288)/255)) if d<=524288 else 0
        shift,index = divmod(round(d*94548/2**24),256) if d<1048576 else (31,0)
        return round(round(32768*2**(-index/256))/2**shift)
    out, exact = [],[]
    for i in range(0,512,32):
        s = [sum(a*b for a,b in zip(q[i:i+32],k[j:j+32])) for j in range(0,512,32)]
        m, g = max(s[:8]),max(s)
        h = [math.exp((a-g)/65536) for a in s]
        alpha = weight(g-m)
        w = [weight((m if j<8 else g)-a) for j,a in enumerate(s)]
        den = 2*sum(w[8:])+round(sum(w[:8])*alpha/16384)
        for c in range(32):
            vc = v[c::32]
            exact.append(sum(a*b for a,b in zip(vc,h))/sum(h)/256)
            t = [a*b for a,b in zip(vc,w)]
            num = sum(t[8:])+round(sum(t[:8])*alpha/32768)
            out.append(min(65535,round(2*num/den)))
    return out, exact

def run():
    files = [locate(f.strip()) for f in locate('filelist_sim.f').read_text().splitlines() if f.strip()]
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        build = root/'build'
        build.mkdir()
        for mode in ('lut','base2'):
            args = ['iverilog','-g2012','-s','tb_flash_attention','-o','run.vvp',*files]
            if mode=='base2':
                args.extend(['-s','tb_override_base2',locate('sim/tb_override_base2.v')])
            subprocess.run(args,cwd=root,check=True)
            for name,q,k,v in cases():
                expected,exact = reference(q,k,v,mode)
                for key,ls in zip(('q','k','v','expected'),(q,k,v,expected)):
                    (build/(key+'.mem')).write_text(''.join(f'{x:04x}\n' for x in ls))
                output = build/'rtl_output.mem'
                output.unlink(missing_ok=True)
                log = subprocess.check_output(['vvp','-n','run.vvp'],cwd=root,text=True,timeout=60)
                cycles = re.search(r'PASS: all 512 output words match golden \((\d+) compute cycles\)',log)
                got = [int(x,16) for x in output.read_text().split()]
                if got!=expected or not cycles:
                    raise ValueError((name,mode,log[:400]))
                err = [abs(a/256-b) for a,b in zip(got,exact)]
                yield [name,mode,len(got),cycles[1],sum(err)/len(err),max(err),got[0]/256,exact[0]]

if __name__ == '__main__':
    rows = csv.writer(sys.stdout,lineterminator='\n')
    rows.writerow('case,mode,matched,cycles,mae_float64,max_abs_float64,rtl_first,float64_first'.split(','))
    rows.writerows(run())
