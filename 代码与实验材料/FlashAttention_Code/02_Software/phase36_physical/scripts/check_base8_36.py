#!/usr/bin/env python3
"""Record the 8-test base functional gate per new Phase-3.6 version.

Base gate = sample case, P=C=1, E0/E1 x normal/stress x Icarus/XSim = 8 rows.
All rows must be PASS in the live matrix row results, with logs present.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "physical" / "_gates"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    results = {}
    for f in (ROOT / "runs" / "matrix").glob("*/row_result.json"):
        d = json.loads(f.read_text(encoding="utf-8"))["result"]
        k = (d["version"], d["sim"], d["case"], d["exp"], d["prefetch"], d["cross"], d["profile"])
        results[k] = d
    ok_all = True
    for ver in ("V4-R", "V4-H", "V4-RH"):
        lines = [f"# base8 functional gate for {ver} (Phase-3.6 matrix, sample, P=1, C=1)"]
        npass = 0
        for sim in ("icarus", "xsim"):
            for exp in ("0", "1"):
                for prof in ("normal", "stress"):
                    k = (ver, sim, "sample", exp, "1", "1", prof)
                    d = results.get(k, {})
                    st = d.get("status", "MISSING")
                    logp = d.get("log_path", "")
                    log_ok = bool(logp) and (ROOT / logp).exists()
                    if st == "PASS" and log_ok:
                        npass += 1
                    lines.append(f"{ver},{sim},sample,E{exp},P1,C1,{prof},status={st},cycles={d.get('cycles')},"
                                 f"mismatches={d.get('mismatches')},log={logp},log_exists={log_ok}")
        ok = npass == 8
        ok_all = ok_all and ok
        lines.append(f"BASE8_RESULT version={ver} pass={npass}/8 gate={'PASS' if ok else 'FAIL'}")
        (OUT / f"{ver}_base8.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{ver}: {npass}/8 {'PASS' if ok else 'FAIL'}")
    if not ok_all:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
