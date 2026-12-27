#!/bin/bash
set -e
cd "$(dirname "$0")"
source setup.sh
test ! -e "$1.log"
{
  date -Ins
  printf '%q ' bash gate304.sh "$@"; printf '\n'
  set +e
  out=$1; shift
  python3 -B -u gate304.py --out "$out" --src ../impl/fast14/fast/design --models export_fast304/models --short --runs "$@"
  result=$?
  date -Ins
  echo "EXIT $result"
  exit "$result"
} > "$1.log" 2>&1
