"""Cold starts on unmodified course testbench + course_watch + independent bus observer."""
import csv, gzip, os, re, subprocess, sys, tempfile
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from probe import BASE, COMMON, HERE, ROOT, ref, digest, dump, process

PAIR=HERE.parent/'softmax/rtl2'
SM='0de39885d36d3086747fb509ab2c52774c9b6d877690b3cdd12e0ff61ce57cf4'
COURSE=ROOT/'大作业材料整合/code'
OLD_BUS=ROOT/'work/nz/fa_signoff/research/isolate/sandbox2/full/bus.log'
REQUIRED=b'COURSE cycles=350 first=210 last=350 read_beats=192 write_beats=64 read_words=1536 write_words=512 order=strict\nPASS: all 512 output words match golden (350 compute cycles)\n'

def check_pair():
    filelist=(PAIR/'synth.f').read_bytes()
    assert filelist==(BASE/'synth.f').read_bytes()
    rel=filelist.decode().splitlines()
    assert len(set(rel))==len(rel)==9
    for name in rel:
        assert digest(PAIR/name)==(SM if name=='rtl/opt_sm.v' else digest(BASE/name)),name
    return [PAIR/name for name in rel]

def teacher(out,jobs=2):
    if not __debug__ or not sys.dont_write_bytecode: raise SystemExit("Use python3 -B without -O")
    out.mkdir(exist_ok=False,parents=True)
    rtl=check_pair()
    tb=COURSE/'tb/tb_flash_attention.v'
    ram=COURSE/'rtl/simple_sram_8port.v'
    for path in [tb,ram]:
        assert digest(path)==digest(BASE/'tb'/path.name)
    files=rtl+[tb,ram,COMMON/'tools/course_watch.sv',HERE/'bus.sv']
    (out/'sources.sha256').write_text(''.join(f'{digest(p)}  {p.relative_to(ROOT)}\n'
             for p in [*files,HERE/'teacher.py',HERE/'probe.py',PAIR/'synth.f',BASE/'integer.py',
                       COMMON/'golden/reference.py',BASE/'data/qkv.u16be.gz',BASE/'data/vectors.csv',OLD_BUS]))
    x,meta=ref.public()
    y=ref.integer(x)
    assert len(x)==1200 and len({m['sha'] for m in meta})==1198
    def mem(a):
        return b''.join(b'%04x\n'%int(w) for w in a.flat)
    blocks=OLD_BUS.read_bytes().splitlines(keepends=True)
    assert len(blocks)==307200
    for name,a in zip('qkv',x[0]):
        assert (COURSE/'build'/f'{name}.mem').read_bytes().splitlines()==mem(a).splitlines()

    with tempfile.TemporaryDirectory() as d:
        temp=Path(d)
        process(['iverilog','-g2012','-DFA_EXP_MODE=1','-s','tb_flash_attention','-s','course_watch','-s','bus',
                 '-o',temp/'sim',*files],out,'compile.log',temp)
        with (out/'commands.log').open('a') as f:
            print(f'{jobs} workers. ID 0..1199, separate process and directory each\nvvp -N {temp}/sim',file=f)
        def trial(i):
            with tempfile.TemporaryDirectory(dir=temp) as td:
                build=Path(td)/'build'
                build.mkdir()
                for name,a in zip('qkv',x[i]):
                    (build/f'{name}.mem').write_bytes(mem(a))
                (build/'expected.mem').write_bytes(mem(y[i]))
                r=subprocess.run(['vvp','-N',temp/'sim'],cwd=td,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
                readback=build/'rtl_output.mem'
                return i,r.returncode,r.stdout,(readback.read_bytes() if readback.exists() else b'')
        records=[]
        with ThreadPoolExecutor(max_workers=jobs) as pool, gzip.open(out/'raw.log.gz','xb',compresslevel=4) as raw, \
             gzip.open(out/'rtl_output.mem.gz','xb',compresslevel=4) as output:
            for i,code,log,result in pool.map(trial,range(len(x))):
                raw.write(f'ID {i} EXIT {code}\n'.encode()+log)
                output.write(result)
                assert not code and REQUIRED in log and not re.search(b'FATAL:|ERROR:|FAIL:',log),i
                assert result==mem(y[i]),i
                word_hash=sha256(bytes.fromhex(result.decode())).hexdigest()
                assert word_hash==meta[i]['base2'],i
                bus=[str(i).encode()+b' '+line[4:] for line in log.splitlines(keepends=True) if line.startswith(b'BUS ')]
                assert len(bus)==256,i
                for j,expected in enumerate(blocks[256*i:256*(i+1)]):
                    assert bus[j]==expected,(i,j,expected,bus[j])
                records.append(dict(id=i,group=meta[i]['suite'],input_sha=meta[i]['sha'],actual_sha=word_hash,
                   bus_sha=sha256(b''.join(bus)).hexdigest(),cycles=350,first=210,last=350,reads=192,writes=64,
                   bad_words=0,bad_beats=0,ordered=1))
                if i%200==199: print("teacher completed",i+1,flush=True)
    assert len(records)==1200 and check_pair()==rtl
    dump(out/'frames.csv',records)
    summary=f'PASS BASE2 2 Exp teacher cold processes={len(records)} unique=1198 words=614400 beats=307200\n'
    summary+='start=1 first=210 last=350 cycles=350 read=192 write=64 strict busy done\n'
    summary+='readback texts sha256='+sha256(gzip.decompress((out/'rtl_output.mem.gz').read_bytes())).hexdigest()+'\n'
    summary+='bus identical to archived sync350 raw bus sha256='+digest(OLD_BUS)+'\n'
    (out/'summary.log').write_text(summary)
    print(summary,end='')

if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("destination",type=Path)
    ap.add_argument("--jobs",type=int,default=2,choices=[1,2,3,4])
    args=ap.parse_args()
    teacher(args.destination.resolve(),args.jobs)
