#!/usr/bin/env bash
# Run from host_review. Input and output roots are disjoint, no old captures overwritten.
set -euo pipefail
source ../../../../fpga/env.sh
ulimit -v 400000
if [[ ! ${1-} =~ ^[A-Za-z0-9_-]+$ || -e "$1" ]]; then echo "Supply fresh subdirectory" >&2; exit 1; fi
new="$1"
mkdir "$new"
date -Iseconds
python3 -B collect.py "$new/data"
python3 -B verify.py "$new/data" "$new/report"
python3 -B verify_negative.py "$new/data" "$new/report"
python3 -B host_only.py "$new/data" "$new/report"
python3 -B crosscheck.py "$new/report"
python3 -B native_pair.py "$new/report"
python3 -B cold_read.py "$new/cold"
python3 -B - "$new" <<'PY'
from run import *
d=Path(sys.argv[1])
entries=[]
for p in sorted(x for x in d.rglob('*') if x.is_file()):
    orig=p.relative_to(d)
    if orig.name=='commands.json':
        a,b=[json.loads(x.read_text()) for x in (orig,p)]
        assert len(a)==len(b)==2
        for x,y in zip(a,b):assert x['argv']==y['argv'] and x['exit']==y['exit']
        continue
    assert orig.read_bytes()==p.read_bytes(),orig
    entries.append(sha(p.read_bytes())+'  '+str(orig))
for k in ('report','data','cold'):
    assert {p.relative_to(d) for p in (d/k).rglob('*') if p.is_file()}=={p for p in Path(k).rglob('*') if p.is_file()}
(d/'identical.sha256').write_text('\n'.join(entries)+'\n')
print('PASS identical raw, plan, logs, inputs, and tables',len(entries),'files, all commands and exit codes match')
PY
date -Iseconds
