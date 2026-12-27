#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../../fpga/env.sh
set -u
old=../../../../work/nz/fa_signoff/research/sram
core=../../results/rapid/design
cmp "$old/impl.tcl" "$old/impl02/impl.tcl"
cmp "$old/shell_dual.sv" "$old/impl02/shell.sv"
cmp "$core/design.xdc" "$old/impl02/design.xdc"
mkdir impl
cp -R "$core/rtl" "$core/synth.f" "$core/design.xdc" "$old/impl.tcl" impl/
cp "$old/shell_dual.sv" impl/shell.sv
cd impl
python3 -B - <<'PY'
import json,hashlib,sys
from pathlib import Path
h=json.loads(Path('../../../results/rapid/config.json').read_text())['sha256']
assert len(h)==11 and set(h)==set(Path('synth.f').read_text().splitlines()+['design.xdc','synth.f'])
for k,v in h.items():assert hashlib.sha256(Path(k).read_bytes()).hexdigest()==v
sys.path.insert(0,'../../../numeric')
import model
x=model.ref.public()[0][:1]
y=model.integer(x,'wide_eq',11)
Path('teacher.mem').write_text(''.join('%04x\n'%a for arr in (x,y) for a in arr.ravel()))
PY
sha256sum $(cat synth.f) design.xdc synth.f shell.sv impl.tcl ../smoke.sv teacher.mem > inputs.sha256
iverilog -g2012 -s smoke -o smoke.vvp -f synth.f shell.sv ../smoke.sv > smoke.compile 2>&1
vvp -N smoke.vvp > smoke.log
grep -Fx "PASS teacher cycles=320 readback=512" smoke.log
while [[ $(awk '/^MemAvailable:/{print $2}' /proc/meminfo) -le 10485760 ]]; do sleep 10; done
date -Iseconds > timeline
awk '/MemAvailable:/{print;exit ($2<=10485760)}' /proc/meminfo | tee -a timeline
/usr/bin/time -v -o usage.log vivado -mode batch -source impl.tcl > console.log 2>&1
date -Iseconds >> timeline
grep -Fx INTEGRATION_COMPLETE console.log
sha256sum --quiet -c inputs.sha256
sha256sum *.dcp > checkpoints.sha256
echo 'exit 0' >> timeline
