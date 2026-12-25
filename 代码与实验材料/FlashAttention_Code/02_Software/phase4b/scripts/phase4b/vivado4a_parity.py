#!/usr/bin/env python3
"""Compare re-run Vivado dot_ref / dot_qkv0 rows with preserved 4A reports."""
from __future__ import annotations
import argparse, csv, json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def rows(p):
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old-root", type=Path, default=Path(os.environ.get("FA4B_OLD_4A_ROOT", "C:/fa4a")))
    a = ap.parse_args()
    old_p = a.old_root / "reports" / "synth4a.csv"
    if not old_p.is_file():
        out = {"available": False, "note": "old 4A report missing; not fabricated"}
    else:
        old = {r.get("kind") or r.get("target") or r.get("name"): r for r in rows(old_p)}
        # old csv has header without names; identify by synth top field
        bytop = {r.get("top") or r.get("synth_top"): r for r in rows(old_p)}
        new = {r["target"]: r for r in rows(ROOT / "reports" / "synth.csv")}
        fields = ["lut", "ff", "dsp", "bram", "carry4", "wns_ns", "whs_ns", "wpws_ns",
                  "route_complete", "routing_errors", "blocking_drc", "status"]
        out = {"available": True, "old_report": "4A preserved tree: reports/synth4a.csv",
               "old_zip_sha256": "2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431",
               "comparisons": {}}
        for top, target in [("synth_dot_ref", "dot_ref"), ("synth_dot_qkv0", "dot_qkv0")]:
            o = bytop.get(top)
            n = new.get(target)
            comp = {}
            for f in fields:
                ov = o.get(f) if o else None
                nv = n.get(f) if n else None
                if ov is None:
                    comp[f] = {"old": "NA (column absent in 4A report)", "new": nv, "match": None, "note": "not comparable: 4A CSV column absent"}
                else:
                    comp[f] = {"old": ov, "new": nv, "match": str(ov) == str(nv)}
            out["comparisons"][target] = {"synth_top": top, "old_found": o is not None,
                                          "new_found": n is not None, "fields": comp,
                                          "all_match": bool(o and n and all(v["match"] is True for v in comp.values() if v["match"] is not None))}
        out["all_match"] = all(v["all_match"] for v in out["comparisons"].values())
    (ROOT / "reports" / "vivado4a_parity.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "comparisons"}, indent=2))


if __name__ == "__main__":
    main()
