#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")/.."
source ../../fpga/env.sh
set -u
d=$(mktemp -d "$PWD/control/tmp/nrtest.XXXXXXXX")
for task in 'guard6 6 ties' 'guard4 4 ties' 'guard 8 ties' 'test320 3 nr'; do
    read -r key n suffix <<< "$task"
    src="results/$key/design/rtl/div.sv"
    sha256sum "$src"
    iverilog -g2012 -s check_$suffix -Pcheck_$suffix.LAT=$n -o "$d/sim" "$src" "control/check_$suffix.sv"
    vvp -N "$d/sim"
done
rm "$d/sim"
rmdir "$d"
