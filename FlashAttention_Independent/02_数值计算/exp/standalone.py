"""Generate the independent checks even if the sibling numeric results are absent."""
import sys, subprocess, tempfile
from prepare import HOME, ref, Path, np
from stress import run

SCRIPT="""
from pathlib import Path
from pressure import make
from model import evaluate
import numpy as np
import sys
root=Path(sys.argv[1])
extra,_=make()
extra.astype(">u2").tofile(root/"stress.qkv.u16be")
x=np.fromfile(root/"inputs.u16be",">u2").reshape(-1,3,16,32)
for label,a in (("public",x),("stress",extra)):
    evaluate(a,pmode="curve10")["out"].astype(">u2").tofile(root/("curve10."+label+".u16be"))
"""

if __name__=="__main__":
    out=Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="curve-independent-") as tmp:
        tmp=Path(tmp)
        ref.public()[0].astype(">u2").tofile(tmp/"inputs.u16be")
        subprocess.run([sys.executable,"-B","-c",SCRIPT,tmp],cwd=HOME.parent/"numeric",check=True)
        run(out,tmp)
