#!/usr/bin/env bash
# Report whether a fresh full run reproduced the cone prediction. No simulation is launched.
set -eo pipefail
cd "$(dirname "$0")"
source ../../../fpga/env.sh
set -u
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
mode=${1:-fast-extra}
case "$mode" in slow-extra|fast-extra) ;; *) echo "Unsupported mode $mode" >&2; exit 2;; esac
full="gate_g6_$mode"
folder="verify_guard6/$mode"
mkdir -p verify_guard6
exec 9>"verify_guard6/$mode.lock"
if ! flock -n 9; then echo "$mode already being checked"; exit 0; fi
deadline=$((SECONDS+4500))
if [ ! -s "$full/$mode/result.json" ]; then
  printf 'Waiting for %s %s\n' "$full/$mode/result.json" "$(date -Iseconds)"
  while [ ! -s "$full/$mode/result.json" ]; do
    if [ "$SECONDS" -gt "$deadline" ]; then echo "NO_RESULT $mode"; exit 3; fi
    sleep 10
  done
fi
if [ ! -s "$folder/dynamic/details.json" ]; then
  if [ -e "$folder" ]; then echo "Partial previous output in $folder, inspect first" >&2; exit 4; fi
  taskset -c 8,10,12,14 python3 -B guard_fault.py trace_guard6 "$mode" verify_guard6 --full "$full"
fi
taskset -c 8,10,12,14 python3 -B - "$mode" <<'PY'
from pathlib import Path
import json,sys,hashlib
mode=sys.argv[1]
def read(path): return json.loads(path.read_text())
out=Path('verify_guard6')/mode
full=Path('gate_g6_'+mode)
fault=read(out/'failure'/mode/'explain.json')
source=read(Path('prediction_guard6')/mode/'prediction.json')
match=read(out/'compare.json')
dynamic=read(out/'dynamic/details.json')
actual=read(full/mode/'result.json')
# Verify that the evidence being compared comes from the same data, including netlist and SDF.
hashof=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for folder in [out,out/'dynamic',out/'failure'/mode,full/mode]:
    for line in (folder/'inputs.sha256').read_text().splitlines():
        sha,link=line.split('  ',1)
        assert hashof(folder/link)==sha,link
cfg=read(full/'config.json')
assert cfg['recipe']['mode']=='wide_eq' and cfg['cycles']==323
assert hashof(full/'bench.sv')==hashof(Path('gate_rtl/guard6/bench.sv'))
assert read(full/'annotations.json')['netlist']==hashof(Path('../results/guard6/probe/post_time.v'))
passive=fault.get('monitor',{})
first=passive.get('first_difference') or {}
same=(actual['status']=='FAIL' and 'bad address or enable' in actual.get('error','')
      and match['matched']==match['full_snapshots'] and match['first_mismatch'] is None
      and source['matching_prefix']==passive.get('matched_prefix')
      and source['edge_ps']==passive.get('edge_ps') and source['first_fault_cycle']==passive.get('cycle')
      and source['first_different']==first.get('got',[])[:9])
report={'mode':mode,'full_gate_status':actual['status'],'prediction_reproduced':same,
        'matched':match['matched'],'observations':match['full_snapshots'],
        'first_fault_edge_ps':passive.get('edge_ps'),'cycle':passive.get('cycle'),
        'address':first.get('got',[None]*9)[8],
        'cone_only_bit_positions':source['unknown_positions'],
        'cq_observation':dynamic['cq_count'],'wire_observation':dynamic['wire_count']}
target=out/'verdict.json'
if target.exists(): assert report==read(target)
else: target.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
if not same: raise SystemExit(5)
PY
