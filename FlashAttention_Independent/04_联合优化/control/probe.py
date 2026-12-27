"""Reopen routed OOC checkpoints in an isolated workspace. No change to XDC."""
from audit import hist,P,T,txt
import subprocess,sys,re
mode,*keys=sys.argv[1:]
if mode not in ['probe','export','both'] or not keys:raise ValueError(sys.argv)
out=P/'control'/('inspect_'+mode+'_'+'_'.join(keys));out.mkdir()
argv=['vivado','-mode','batch','-source',str(P/'physical/reopen.tcl'),'-tclargs',mode]
for k in keys:
    parent=T/k;parent.mkdir(exist_ok=True)
    dcp=hist.get(k,parent/'ooc')/'result.dcp'
    dest=parent/('probe' if mode!='export' else 'export')
    if not dcp.is_file() or dest.exists():raise ValueError((k,dcp,dest))
    argv.extend([str(dcp),str(dest)])
with (out/'console.log').open('w') as f:
    subprocess.run(argv,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True)
log=txt(out/'console.log')
assert len(re.findall('^DONE ',log,re.M))==len(keys)
print('DONE',mode,keys,flush=True)
