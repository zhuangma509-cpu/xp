#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-quick}
case "$mode" in
  quick) n=2 ;;
  full|audit) n=1200 ;;
  *) echo "Usage: bash verify/run.sh [quick|full|audit]" >&2; exit 2 ;;
esac
export OPENBLAS_NUM_THREADS=1
d=$(mktemp -d /tmp/fa-fp8-check.XXXXXXXX)
echo "results $d"
exec > >(tee "$d/check.log") 2>&1
python3 -B spec/check.py --out "$d/spec"
cmp spec/evidence/SHA256SUMS "$d/spec/SHA256SUMS"
(cd spec/evidence && sha256sum --check --quiet SHA256SUMS)
if [[ "$mode" == audit ]]; then
  python3 -B verify/audit.py
  python3 -B verify/public.py --replay verify/public --out "$d/public"
  python3 -B verify/array_verify.py --replay verify/array --out "$d/array"
  cmp "$d/public/frames.csv" verify/public/frames.csv
  cmp "$d/array/frames.csv" verify/array/frames.csv
  python3 -B verify/score_report.py --root "$d" --out "$d/scores.csv"
  cmp "$d/scores.csv" verify/scores.csv
else
  python3 -B verify/units.py --out "$d/units"
  python3 -B verify/public.py --out "$d/public" --jobs 4 --frames "$n"
  python3 -B verify/array_verify.py --out "$d/array" --jobs 4 --frames "$n"
  if [[ "$mode" == full ]]; then
    for unit in units public array; do
      cmp "$d/$unit/SHA256SUMS" "verify/$unit/SHA256SUMS"
    done
  fi
fi
echo "PASS verify/run.sh $mode"
