"""Toggle the two existing scheduling options while keeping the testbench and official data fixed."""
from check_fa import locate, cases, reference, tempfile, Path, subprocess, re, csv, sys

def check():
    sources=[locate(f.strip()) for f in locate('filelist_sim.f').read_text().splitlines() if f.strip()]
    _,q,k,v=next(cases())
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        build=root/'build'
        build.mkdir()
        for exp,mode in enumerate(('lut','base2')):
            expected,_=reference(q,k,v,mode)
            for key,words in zip(('q','k','v','expected'),(q,k,v,expected)):
                (build/(key+'.mem')).write_text(''.join(f'{x:04x}\n' for x in words))
            for p,c in ((0,0),(0,1),(1,0),(1,1)):
                (root/'opts.v').write_text(f"""module opts;
                defparam tb_flash_attention.dut.ENABLE_PREFETCH={p};
                defparam tb_flash_attention.dut.ENABLE_CROSS_Q={c};
                defparam tb_flash_attention.dut.EXP_MODE={exp};
                endmodule
                """)
                subprocess.run(['iverilog','-g2012','-s','tb_flash_attention','-s','opts','-o','test.vvp',*sources,'opts.v'],cwd=root,check=True)
                out=build/'rtl_output.mem'
                out.unlink(missing_ok=True)
                log=subprocess.check_output(['vvp','-n','test.vvp'],cwd=root,text=True,timeout=60)
                match=re.search(r'PASS: all 512 output words match golden \((\d+) compute cycles\)',log)
                if not match or [int(x,16) for x in out.read_text().split()]!=expected:raise ValueError(log[:400])
                yield [mode,p,c,512,int(match[1])]
if __name__=='__main__':
    rows=csv.writer(sys.stdout,lineterminator='\n')
    rows.writerow(['mode','prefetch','cross_q','matched','cycles'])
    rows.writerows(check())
