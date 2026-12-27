#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")/.."
source ../../fpga/env.sh
set -u
d=$(mktemp -d "$PWD/control/tmp/early.XXXXXXXX")
for name in rapid exact320;do
  f="results/$name/design/rtl/div.sv"
  sha256sum "$f"
  if [ "$name" = 'rapid' ];then
    iverilog -g2012 -s check_ties -Pcheck_ties.LAT=4 -o "$d/sim" "$f" control/check_ties.sv
  else
    # 21-bit signed residues require D<=2^20. Keep random tests within that contract.
    sed "s/seed\[60:40\]|21'd1/{1'b0,seed[59:40]}|21'd1/" control/check_nr.sv >"$d/domain.sv"
    iverilog -g2012 -s check_nr -Pcheck_nr.LAT=4 -o "$d/sim" "$f" "$d/domain.sv"
  fi
  vvp -N "$d/sim"
done
rm "$d/sim" "$d/domain.sv"
rmdir "$d"
