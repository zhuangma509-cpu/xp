"""Read a Vivado report folder and an optional log. No timing signoff here."""
from pathlib import Path
import re,json,sys
def audit(folder,log=None):
 d=Path(folder)
 def read(n):return (d/n).read_text(errors='replace')
 t=read('route_timing.rpt')
 m=re.search(r'(?m)^\s*WNS\(ns\)[^\n]*TPWS[^\n]*\n[^\n]*\n([^\n]+)',t)
 if not m:raise ValueError('missing overall min/max + pulse width table')
 fields=m[1].split()
 if len(fields)!=12:raise ValueError('unexpected timing table')
 keys='wns tns setup_fail setup_total whs ths hold_fail hold_total wpws tpws pulse_fail pulse_total'.split()
 o={k:(int(v) if i%4>=2 else float(v)) for i,(k,v) in enumerate(zip(keys,fields))}
 a=read('route_status.rpt')
 for tag,name in [('routable','routable nets'),('routed','fully routed nets'),('errors','nets with routing errors')]:
  o[tag]=int(re.search('of '+name+r'\.+\s*:\s*(\d+)',a)[1])
 o['basic_numeric_ok']=(o['routable']==o['routed']>0 and not o['errors'] and
   all(o[k]>=0 for k in ['wns','whs','wpws']) and all(o[k]==0 for k in ['tns','ths','tpws','setup_fail','hold_fail','pulse_fail']) and
   all(o[k]>0 for k in ['setup_total','hold_total','pulse_total']))
 if log:
  s=Path(log).read_text(errors='replace')
  if 'P361_BEGIN_PHYS' in s and '\nP361_BEGIN_PHYS' in s:
   s=s.rsplit('\nP361_BEGIN_PHYS',1)[1].split('\nP361_END_PHYS')[0]
  o['skip_found']=bool(re.search(r'Vivado_Tcl 4-383|Skipping all physical synthesis optimizations',s,re.I))
  o['phys_command_seen']=bool(re.search(r'(?m)^Command:\s*phys_opt_design\b',s))
  o['log_note']='inspect counts and before/after; no skip message does not prove a change'
 return o
if __name__=='__main__':print(json.dumps(audit(*sys.argv[1:]),indent=2))
