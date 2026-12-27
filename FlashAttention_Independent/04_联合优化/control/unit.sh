#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")/.."
source ../../fpga/env.sh
set -u
for name in exact321 small eco; do
    case $name in
      exact321) n=4;;
      small) n=6;;
      eco) n=8;;
    esac
    f=results/$name/design/rtl/div.sv
    sha256sum "$f"
    iverilog -g2012 -s check_nr -Pcheck_nr.LAT=$n -o control/tmp/nr$n "$f" control/check_nr.sv
    vvp -N control/tmp/nr$n
done
