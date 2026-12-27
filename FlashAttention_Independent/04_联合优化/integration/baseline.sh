#!/usr/bin/env bash
# The same host testbench with BASE2-specific first and final cycle assertions.
set -eo pipefail
cd "$(dirname "$0")"
source ../../../fpga/env.sh
set -u
mkdir basevl
cd basevl
ref=../../../../work/nz/fa_signoff/research/sram/impl02
cp -R "$ref/rtl" "$ref/shell.sv" "$ref/frozen.sha256" "$ref/design.xdc" .
cp ../impl/synth.f .
sha256sum --quiet -c frozen.sha256
while read -r file; do cmp "$file" "../../../common/baseline/fa350/$file"; done < synth.f
cmp shell.sv ../impl/shell.sv
sed -e 's/323/350/g' -e 's/197/210/g' ../host.sv > host.sv
sha256sum ../host.sv host.sv ../baseline.sh synth.f > sources.sha256
verilator --version > version.log
/usr/bin/time -v -o compile.usage verilator --cc --exe --main --timing -Wno-fatal --top-module host --Mdir obj -f synth.f shell.sv host.sv > compile.log 2>&1
/usr/bin/time -v -o make.usage make -C obj -f Vhost.mk -j 1 VERILATOR_ROOT="$VERILATOR_ROOT" > make.log 2>&1
