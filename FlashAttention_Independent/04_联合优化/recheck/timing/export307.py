"""Reopen 12 ns design with the period guard changed in a private reader copy."""
from xrun import HERE, run, stamp, trim, digest
from pathlib import Path
from datetime import datetime
p=Path(__file__).resolve().parent
d=p.parent/'impl/guard12/guard/fresh12/ooc/result.dcp'
f=HERE/'reopen.tcl';out=p/'export307'
assert digest(d)=='af195e33e2611b790974fd1ee1a8e8c5e2a0248fae1042731ca43495ba19a457'
out.mkdir()
script=out/'period12.tcl'
body=f.read_text()
assert body.count('- 14.0)')==1
script.write_text(body.replace('- 14.0)','- 12.0)'))
m=out/'models';print(datetime.now(),flush=True)
stamp(out,[Path(__file__),f,script,d])
log=run(out,'export',['/usr/bin/time','-v','-o','export.usage','vivado','-mode','batch','-source',script,'-tclargs','export',d,m])
assert 'DONE export' in log and digest(d)==(m/'input.sha256').read_text().split()[0]
trim(out)
print(datetime.now(),flush=True)
