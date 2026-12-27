from xrun import HERE, run, stamp, trim, digest
from pathlib import Path
from datetime import datetime
import shutil
p=Path(__file__).resolve().parent
d=HERE.parent/'results/rapid/ooc/result.dcp'
f=HERE/'reopen.tcl'
out=p/'export_rapid'
out.mkdir()
m=out/'models'
print(datetime.now(),flush=True)
stamp(out,[Path(__file__),f,d])
log=run(out,'export',['/usr/bin/time','-v','-o','export.usage','vivado','-mode','batch','-source',f,'-tclargs','export',d,m])
assert 'DONE export' in log and digest(d)==(m/'input.sha256').read_text().split()[0]
trim(out)
print(datetime.now(),flush=True)
