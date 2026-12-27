from xrun import run,trim,stamp,HERE,digest
import datetime,sys,shutil
from pathlib import Path
P=Path(__file__).resolve().parent
dirs={'307':'guard_115/guard','309':'guard309_115/guard309'}
sha={'307':'141c471d677083210246c78880d330d3eb97aacf10350bc139116fd75bb30513','309':'f3e9a63036b25062a253eae72726a21a3827fadad2dc86e257e79b1425b69a61'}
def src(k):return P.parent/'impl'/dirs[k]/'fresh11.5'
def export(k,out):
    out.mkdir();d=src(k)/'ooc/result.dcp';f=HERE/'reopen.tcl'
    assert digest(d)==sha[k]
    script=out/'reopen115.tcl'
    orig=f.read_text();assert orig.count('- 14.0)')==1
    script.write_text(orig.replace('- 14.0)','- 11.5)'))
    m=out/'models';print(datetime.datetime.now().astimezone(),k,d,flush=True)
    stamp(out,[Path(__file__),f,script,d,P.parent/'impl/cores115.sha256'])
    log=run(out,'export',['/usr/bin/time','-v','-o','export.usage','vivado','-mode','batch','-source',script,'-tclargs','export',d,m])
    assert 'DONE export' in log and digest(d)==(m/'input.sha256').read_text().split()[0]
    trim(out);print(datetime.datetime.now().astimezone(),flush=True)
if __name__=='__main__':export(sys.argv[1],P/sys.argv[2])
