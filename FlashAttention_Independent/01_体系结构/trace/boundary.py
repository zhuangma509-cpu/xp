"""Matched fault injections, deliberately outside the course interface."""
from probe import *

def run_boundary(out,pair):
    out.mkdir(exist_ok=False,parents=True)
    rows=[]
    with tempfile.TemporaryDirectory() as t:
        tmp=Path(t)
        src=[BASE/'data/sample'/f'{k}.mem' for k in ('q','k','v','expected')]
        (tmp/'frame0.mem').write_text(''.join('\n'.join(p.read_text().splitlines())+'\n' for p in src))
        for symbol,design in [('base',BASE),('pair',pair),('pair_noassert',pair)]:
            sources=[design/k for k in (design/'synth.f').read_text().splitlines()]
            flags=['-DOTHER_SM'] if design!=BASE else []
            if symbol=="pair_noassert": flags.append("-DSYNTHESIS")
            process(['iverilog','-g2012','-s','observe',*flags,'-o',tmp/'sim',*sources,
                     BASE/'tb/simple_sram_8port.v',HERE/'observe.sv'],out,f"{symbol}.compile.log",tmp)
            for duration in [1,2,4,8,12,16]:
                hi=89+duration
                (tmp/'plan.txt').write_text(f'1\n0 512 1024 1536 0 90 {hi}\n')
                with (out/'commands.log').open('a') as f:
                    print(f'{symbol} inhibit 90..{hi}, ID 0 teacher\nvvp -N sim',file=f)
                run=subprocess.run(['vvp','-N','sim'],cwd=tmp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
                (out/f"{symbol}.{duration}.log.gz").write_bytes(gzip.compress(run.stdout,mtime=0))
                raw=run.stdout.decode().splitlines()
                beats=[fields(line.split()[1:]) for line in raw if line.startswith("C ") and len(line.split())==len(FMT)+1]
                ok=run.returncode==0 and 'PASS 1 frames including aborts' in raw
                failure=next((line for line in raw if 'FATAL:' in line),'')
                assert len(beats)>=108 and all((d['allow']==0)==(90<=d['cycle']<=hi) for d in beats)
                assert (not failure and ok) or (not ok and run.returncode!=0 and symbol.startswith('pair') and failure)
                rows.append(dict(design=symbol,lo=90,hi=hi,steps=duration,exit=run.returncode,
                    capture_qk1_first=next((d['cycle'] for d in beats if d['pop'] and d['pop_tag']==4),''),
                    sm_qk1_first=next((d['cycle'] for d in beats if d['sv'] and d['sq']==0 and d['sk']==1),''),
                    completed=len(beats) if ok else '',error=failure.split('/')[-1]))
    dump(out/'summary.csv',rows)
    return rows

if __name__=='__main__':
    from teacher import check_pair,PAIR
    check_pair()
    run_boundary(Path(sys.argv[1]).resolve(),PAIR)
