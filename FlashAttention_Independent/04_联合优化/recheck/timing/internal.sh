#!/bin/bash
set -e
cd "$(dirname "$0")"
source setup.sh
test ! -e "$1.log"
{
  date -Ins
  printf '%q ' bash internal.sh "$@"; printf '\n'
  set +e
  python3 -B -u inside.py --out "$1" --short --src ../../results/guard6/design --models ../../results/guard6/probe --runs slow-paired
  result=$?
  date -Ins
  echo "EXIT $result"
  exit "$result"
} > "$1.log" 2>&1
