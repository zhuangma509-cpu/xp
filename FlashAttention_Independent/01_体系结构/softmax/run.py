"""Run inside the project environment. Never reuse an output directory."""
import argparse, csv, sys
from pathlib import Path
from hashlib import sha256
import numpy as np
from arithmetic import B, D2, HERE, COMMON, ref, load_x, calculate, compare
from schedule import Config, simulate
from checks import command, enhanced

def write(path,items):
    assert items
    with path.open('x',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for x in items for k in x)),lineterminator='\n')
        w.writeheader()
        w.writerows(items)

def rtl(out,quick):
    x,meta = load_x()
    gold = ref._spec.evaluate(x,'base2')
    records = []
    for n in [8,2]:
        s,r = simulate(Config(lanes=n))
        z = calculate(x,r,n)
        compare(z,gold)
        teacher = command(out,['bash',COMMON/'tools/course.sh',D2 if n==2 else B,B/'data/sample','base2'],f'course_{n}.log')
        assert 'order=strict' in teacher
        record = enhanced(out/f'rtl{n}',n,x,z,r,not quick)
        print(record,flush=True)
        records.append(record)
    write(out/'checks.csv',records)

def main():
    if not __debug__ or not sys.dont_write_bytecode:
        raise SystemExit('Use python3 -B without -O')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--quick',action='store_true')
    p.add_argument('--part',choices=['all','rtl','study','grants'],default='all')
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(exist_ok=False,parents=True)
    for d,man in [(D2,'manifest.sha256'),(B,'SHA256SUMS')]:
        for line in (d/man).read_text().splitlines():
            digest,rel = line.split('  ',1)
            assert sha256((d/rel).read_bytes()).hexdigest()==digest,rel
    if args.part in ('all','rtl'):
        rtl(out,args.quick)
    if args.part in ('all','study'):
        from study import study
        study(out,write,args.quick)
    if args.part in ('all','grants'):
        from grants import grants
        grants(out/'grants',write,args.quick)
    print('PASS',out,flush=True)

if __name__=='__main__':
    main()
