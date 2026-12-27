#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"/../..
source ../../fpga/env.sh
set -u
base="$PWD/recheck/impl"
case $1 in ''|*[!a-zA-Z0-9_-]*) exit 1;; esac
dest="$base/$1"
shift
mkdir "$dest"
mkdir "$dest"/{home,tmp}
export HOME="$dest/home" TMPDIR="$dest/tmp" TEMP="$dest/tmp" TMP="$dest/tmp" MPLCONFIGDIR="$dest/home" PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH="$PWD/control"
unset FA_VIVADO_WORK
cd "$dest"
exec > "$dest/driver.log" 2>&1
date -Is
printf 'bash recheck/impl/start.sh %q ' "${dest##*/}"
printf '%q ' "$@"
echo
awk '/MemAvailable:/{print;exit ($2<=8388608)}' /proc/meminfo
df -h .
test "$(df -kP . | awk 'NR==2{print $4}')" -gt 1572864
which python3 iverilog vivado
python3 --version
sha256sum "$base/start.sh" "$base/$1"
/usr/bin/time -v -o usage.log python3 -B -u "$base/$1" "${@:2}"
date -Is
echo FINISHED
