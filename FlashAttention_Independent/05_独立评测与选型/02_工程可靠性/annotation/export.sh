#!/usr/bin/env bash
set -euo pipefail
cp reopen.tcl "$BATCH"
sha256sum reopen.tcl >> "$BATCH/scripts.sha256"
dcp="$(realpath ../physical/runs/r1/guard307_bare_11p5/final.dcp)"
cd "$BATCH"
echo "c67e8908274fcaddaee6ec80c5584efdedc833c69e82e65e2677526d66675aa3  $dcp" > input.sha256
sha256sum -c input.sha256
cp --reflink=auto "$dcp" original.dcp
cmp "$dcp" original.dcp
set -x
/usr/bin/time -v -o reopen.usage vivado -mode batch -source reopen.tcl -tclargs original.dcp > command.log 2>&1
set +x
sha256sum -c input.sha256
cmp "$dcp" original.dcp
rm original.dcp
