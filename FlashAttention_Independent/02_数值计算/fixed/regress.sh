#!/usr/bin/env bash
# Run from fpga/env.sh environment after build.py and numeric references.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(realpath "$1")
n=$(realpath "$2")
shift 2
for m in "$@"; do
   dir="$out/$m"
   (cd "$dir/design" && sha256sum -c candidate.sha256) > "$dir/verify.log"
   python3 -B "$here/../sim/check.py" "$dir/design" "$n/$m.public.u16be" "$dir/rtl" \
       --stress "$n/stress.qkv.u16be" "$n/$m.stress.u16be" --jobs "${JOBS:-6}" --protocol full \
       2>&1 | tee "$dir/rtl.log"
done
