"""Deliberate one-bit oracle corruption. Expect failure at the first altered write."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent


def run(root, oracle):
    folder=root/"negative"
    folder.mkdir()
    payload=bytearray((oracle/"u10.public.u16be").read_bytes())
    # frame 1, output index 511, lane 7, write at tick 350.
    word=2*512-1
    payload[2*word+1]^=1
    target=folder/"one_bad_word.u16be"
    target.write_bytes(payload)
    with (folder/"driver.log").open("w") as f:
        proc=subprocess.run([sys.executable,"-B",HERE.parent/"sim/check.py",root/"u10/design",target,
                             folder/"rtl","--start","1","--count","1","--jobs","1","--protocol","none"],
                            stdout=f,stderr=subprocess.STDOUT,timeout=90)
    failure=(folder/"rtl/failure.log").read_text()
    expected = r"id 1 c 350 O\[511\]=([0-9a-f]+) expected ([0-9a-f]+)"
    m=re.search(expected,failure,re.I)
    if not proc.returncode or m is None or (int(m[1],16)^int(m[2],16))!=1:
        raise ValueError(failure[-900:])
    line=f"PASS negative control rejected: rc={proc.returncode} {m[0]} lane=7 addr=2047"
    (folder/"expected_failure.log").write_text(line+"\n")
    print(line)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("oracle",type=Path)
    args=p.parse_args()
    run(args.root.resolve(),args.oracle.resolve())
