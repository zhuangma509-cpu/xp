#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../../fpga/env.sh
set -u
mkdir "$1"
out="$PWD/$1"
cd impl
sha256sum --quiet -c inputs.sha256
sha256sum ../host.sv ../compile.sh > "$out/sources.sha256"
case $1 in
  iv)
    iverilog -V > "$out/version.log" 2>&1
    iverilog -g2012 -s host -o "$out/host.vvp" -f synth.f shell.sv ../host.sv > "$out/compile.log" 2>&1
    ;;
  vl)
    verilator --version > "$out/version.log"
    /usr/bin/time -v -o "$out/compile.usage" verilator --cc --exe --main --timing -Wno-fatal --top-module host --Mdir ../vl/obj -f synth.f shell.sv ../host.sv > "$out/compile.log" 2>&1
    /usr/bin/time -v -o "$out/make.usage" make -C ../vl/obj -f Vhost.mk -j 1 VERILATOR_ROOT="$VERILATOR_ROOT" > "$out/make.log" 2>&1
    ;;
  *) exit 2;;
esac
