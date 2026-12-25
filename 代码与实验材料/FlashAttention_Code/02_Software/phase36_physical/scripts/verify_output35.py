#!/usr/bin/env python3
"""External result checker for Phase-3.5 full-run evidence.

Returns 0 only when the 512 output words match the expected file and the
simulation summary is clean.  Used both for the clean control (expected rc=0)
and for negative copies where a tampered expectation or injected duplicate
write must make the checker exit non-zero at the first bad output word.
"""
import argparse
import sys
from pathlib import Path


def read_words(path):
    words = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        for tok in line.split():
            words.append(int(tok, 16) & 0xFFFF)
    return words


def read_kv(path):
    out = {}
    if not path or not Path(path).exists():
        return out
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--expected", required=True)
    ap.add_argument("--actual", required=True)
    ap.add_argument("--summary")
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    errors = []
    if not Path(args.expected).exists():
        errors.append(f"missing expected file {args.expected}")
        exp = []
    else:
        exp = read_words(args.expected)
    if not Path(args.actual).exists():
        errors.append(f"missing actual file {args.actual}")
        act = []
    else:
        act = read_words(args.actual)
    if exp and len(exp) != 512:
        errors.append(f"expected word count {len(exp)} != 512")
    if act and len(act) != 512:
        errors.append(f"actual word count {len(act)} != 512")

    mism = []
    for i in range(min(len(exp), len(act))):
        if exp[i] != act[i]:
            mism.append((i, exp[i], act[i]))
            if len(mism) <= 8:
                print(f"FAIL: output O[{i}] expected {exp[i]:04x} got {act[i]:04x}")
    if mism:
        print(f"FAIL: total output mismatches={len(mism)} first_index={mism[0][0]} "
              f"expected={mism[0][1]:04x} actual={mism[0][2]:04x}")
        errors.append(f"{len(mism)} output mismatches at O[{mism[0][0]}]")

    kv = read_kv(args.summary) if args.summary else {}
    if args.summary:
        if not kv:
            errors.append(f"missing/empty summary {args.summary}")
        if kv.get("status") != "PASS":
            errors.append(f"summary status={kv.get('status')!r}")
        if kv.get("mismatches", "0") not in ("0", "00"):
            errors.append(f"summary mismatches={kv.get('mismatches')}")
        if kv.get("protocol_errors", "0") not in ("0", "00"):
            errors.append(f"summary protocol_errors={kv.get('protocol_errors')}")
        if kv.get("dup", "0") not in ("0", "00"):
            errors.append(f"summary duplicate_writes={kv.get('dup')}")
        if kv.get("errors_total", "0") not in ("0", "00"):
            errors.append(f"summary errors_total={kv.get('errors_total')}")

    label = args.label or Path(args.actual).parent.name
    if errors:
        print(f"{label}: CHECK_FAIL rc=1 reasons={' ; '.join(errors)}")
        return 1
    print(f"{label}: CHECK_PASS 512 words match, summary clean, rc=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
