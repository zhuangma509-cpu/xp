#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../../fpga/env.sh
set -u
key=$2
case $key in
    guard6) C=323 NS=12 split=0 base=lock src=../../results/guard6/design ;;
    fast)   C=304 NS=14 split=1 base=lock src=../split/fast/design ;;
    guard)  C=307 NS=12 split=1 base=extra src=../split/guard/design ;;
    B8)     C=350 NS=14 split=0 base=lock src=../../integration/basevl ;;
    *) exit 2 ;;
esac
test "$1" = "$(basename "$1")"
mkdir "$1/$key"
sha256sum --quiet -c LOCK.sha256
sha256sum --quiet -c EXTRA.sha256
(cd "$src" && sha256sum --quiet -c "$OLDPWD/$base/$key/nine.sha256")
cp "$base/$key/sources.f" "$1/$key"
cd "$1/$key"
sha256sum -c --quiet "../../$base/$key/inputs.sha256" --ignore-missing
sha256sum ../../{audit.sv,shell.sv,compile.sh} $(cat sources.f) > source.sha256
iverilog -V > tools.log 2>&1
verilator --version >> tools.log
iverilog -g2012 -s audit -Paudit.CYCLES=$C -Paudit.NS=$NS -Paudit.SPLIT=$split -o audit.vvp -f sources.f ../../shell.sv ../../audit.sv > compile.iv 2>&1
/usr/bin/time -v -o compile.usage verilator --cc --exe --main --timing -Wno-fatal --top-module audit --Mdir obj -GCYCLES=$C -GNS=$NS -GSPLIT=$split -f sources.f ../../shell.sv ../../audit.sv > compile.vl 2>&1
/usr/bin/time -v -o make.usage make -C obj -f Vaudit.mk -j 1 VERILATOR_ROOT="$VERILATOR_ROOT" > make.log 2>&1
