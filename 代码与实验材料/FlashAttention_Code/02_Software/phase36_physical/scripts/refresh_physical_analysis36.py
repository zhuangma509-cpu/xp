#!/usr/bin/env python3
"""Re-parse every completed physical run summary with the current classifier."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import physical36 as P  # noqa: E402


def main():
    n = 0
    for d in sorted(P.PHYS.iterdir()):
        if not d.is_dir() or not (d / "summary.json").exists() or not (d / "run_info.json").exists():
            continue
        j = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        if j.get("top") != P.TOP:
            continue
        res = P.parse_run(d.name, d)
        for k in ("reused_from_phase35", "reused_note"):
            if k in j and k not in res:
                res[k] = j[k]
        ea = res.get("endpoint_analysis") or {}
        d.joinpath("summary.json").write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[refresh] {d.name} route={res.get('stage_status_raw', {}).get('route')} "
              f"ooc_pass={res.get('ooc_pass')} rows={ea.get('rows')} "
              f"endpoint_classes={sorted((ea.get('endpoint_classes') or {}).keys())}", flush=True)
        n += 1
    P.write_physical_csv()
    print(f"refreshed={n}")


if __name__ == "__main__":
    main()
