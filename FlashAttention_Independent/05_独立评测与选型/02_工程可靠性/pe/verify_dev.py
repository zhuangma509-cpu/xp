"""Development cross-check only. The evaluator never imports or executes this file."""
from oracle import compute, MODES
from pathlib import Path
from hashlib import sha256
import sys, json

source = Path(__file__).resolve().parent.parent / 'rtl/dev_input'
qkv = (source / 'qkv.u16be').read_bytes()
if len(qkv)!=1241*3072 or sha256(qkv).hexdigest()!='a7fcd421a01184fcc2fc7c5162f7a59d76448396f77574f302a77a403e1576ab':
    raise ValueError("dev qkv")
for model in MODES:
    result = b''.join(compute(qkv[i:i+3072],model)[0] for i in range(0,len(qkv),3072))
    stored = (source / f'{model}.u16be').read_bytes()
    if result!=stored:
        raise ValueError((model,"dev mismatch"))
    print(model, "frames", len(result)//1024, "words", len(result)//2, "sha256", sha256(result).hexdigest(), flush=True)
