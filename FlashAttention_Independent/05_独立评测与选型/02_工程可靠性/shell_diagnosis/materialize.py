"""Use the same graph closure and stimulus generator with the correct terminal tick of each shell."""
from pathlib import Path
import sys
A=Path(__file__).resolve().parent
for kind in ('prepare','experiment'):
    body=(A/(kind+'.py')).read_text()
    body=body.replace('from inside import *',"from inside import *\ntags=['guard6_orig_12','guard307_overlap_12']")
    body=body.replace('307 if \'orig\' in tag else 322','323 if \'orig\' in tag else 306').replace('in (3525,3540)','in (3541,3524)')
    body=body.replace('3526 if \'orig\' in tag else 3541','3542 if \'orig\' in tag else 3525')
    body=body.replace("A/'"+kind+".py'","A/'"+kind+"_cross.py'")
    p=A/(kind+'_cross.py')
    with p.open('x') as f:f.write(body)
