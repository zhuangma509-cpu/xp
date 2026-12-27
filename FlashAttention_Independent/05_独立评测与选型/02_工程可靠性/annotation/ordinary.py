from runner import *
from collections import Counter
check()
for cmd in [['iverilog','-V'],['vvp','-V'],['verilator','--version']]:call(B,cmd[0]+'_version',*cmd)
for exe in ['iverilog','vvp','verilator','vsim','xrun','vcs','cvc']:
    print(exe,shutil.which(exe))
ordinary=(A/'ordinary.v').read_text()
sdf=(A/'ordinary.sdf').read_text()
variants=dict(no=None,iopath=sdf[:sdf.rfind('(CELL\n')]+')\n',full=sdf,open=sdf[:-6],pulse=sdf.replace('(ABSOLUTE','(PATHPULSE (50.0))\n    (ABSOLUTE',2))
def run_iv(d,ann,top='check'):
    flags=['-DBACK'] if ann else []
    rc=call(d,'compile','iverilog','-g2012','-gspecify','-Tmax',*flags,'-s',top,'-o','runner','bench.v')
    simrc=None
    if rc==0:
        simrc=call(d,'sim','vvp','-N','runner','-sdf-verbose')
        (d/'runner').unlink()
    print(d.name,rc,simrc)
    dump(d/'return.json',dict(compile=rc,sim=simrc))
for engine in ('iv','x','vl'):
    for mode,doc in variants.items():
        if engine=='vl' and mode!='no':continue
        d=B/(engine+'_'+mode);d.mkdir()
        (d/'bench.v').write_text(ordinary)
        if doc:(d/'sample.sdf').write_text(doc)
        if engine=='iv':run_iv(d,doc)
        elif engine=='x':xrun(d,lib=False,annotate=bool(doc))
        else:
            rc=call(d,'compile','verilator','--binary','--timing','--top-module','check','-j','1','bench.v')
            rc2=None
            if rc==0:
                rc2=call(d,'sim','obj_dir/Vcheck')
                shutil.rmtree(d/'obj_dir')
            dump(d/'return.json',dict(compile=rc,sim=rc2))
            print(d.name,rc,rc2)
# Run the existing plain Verilog (no AMD HDL) narrow pulses. Keep the same setup vectors and clocks.
hist=A.parents[2]/'04_联合优化/recheck/sdf_review/run1'
tb=(hist/'plain_ug900/tb.v').read_text()
with (B/'fixtures.sha256').open('x') as f:
    for p in (A/'ordinary.v',A/'ordinary.sdf',hist/'plain_ug900/tb.v',hist/'plain_ug900/cell.sdf',hist/'plain_ug900/xsim.log',hist/'three.txt',hist/'five.txt'):
        print(sha(p),os.path.relpath(p,A),sep='  ',file=f)
for ann in [False,True]:
    d=B/('iv_vectors_sdf' if ann else 'iv_vectors_spec');d.mkdir()
    for p in ['three.txt','five.txt']:shutil.copyfile(hist/p,d/p)
    bench=tb
    if ann:
        bench=tb.replace(' flash_attention_top dut();',' flash_attention_top dut();\n initial $sdf_annotate("sample.sdf",dut);')
        shutil.copyfile(hist/'plain_ug900/cell.sdf',d/'sample.sdf')
    (d/'bench.v').write_text(bench)
    run_iv(d,ann,'tb')
