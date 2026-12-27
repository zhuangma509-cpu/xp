"""Hold the internal grant low after computation starts. This is not an SRAM input."""
from probe import probe,HERE
import argparse,gzip
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('sweep',type=Path);p.add_argument('dest',type=Path)
a=p.parse_args()
for name,fifo in [('d8qpf_pair',True),('d8qps_pair',False)]:
    dest=a.dest/name
    try:
        result=probe(a.sweep/name/'design',dest,layout='pair',depth=8,q=True,pv=True,wave=True,ids=(0,),fault=(210,246))
    except RuntimeError as error:
        assert not fifo
        msg=gzip.decompress((dest/'events.log.gz').read_bytes()).decode()
        assert 'unbuffered wave backpressure' in msg
        cycle=int([ln for ln in msg.splitlines() if ln.startswith('M ')][-1].split()[1])
        print('EXPECTED FAILURE',name,cycle)
    else:
        assert fifo
        print('PASS',name,result)
