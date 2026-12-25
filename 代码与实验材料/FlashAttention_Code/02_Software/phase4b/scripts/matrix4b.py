#!/usr/bin/env python3
"""Generate Phase 4B freeze record and software matrix (dev-old then full)."""
from __future__ import annotations
import argparse, csv, json, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8
import matrix_model as MM


def sha(p: Path) -> str:
    return FP8.sha_file(p)


def write_csv(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def aggregate(rows, case_meta):
    agg = {}
    for c in MM.CONFIGS:
        rs = [(i, m) for cfg, i, m in rows if cfg == c]
        maes = np.array([m["mae"] for i, m in rs])
        worst = max(rs, key=lambda t: t[1]["mae"])
        if c == "REF":
            wtl = (0, len(rs), 0)
        else:
            ref_by_i = {i: m for cfg, i, m in rows if cfg == "REF"}
            wins = sum(1 for i, m in rs if m["mae"] < ref_by_i[i]["mae"] - 1e-15)
            losses = sum(1 for i, m in rs if m["mae"] > ref_by_i[i]["mae"] + 1e-15)
            wtl = (wins, len(rs) - wins - losses, losses)
        agg[c] = {
            "n_cases": len(rs),
            "mae": float(maes.mean()),
            "rmse_pooled": float(np.sqrt(np.mean([m["rmse"] ** 2 for _, m in rs]))),
            "max_abs": float(max(m["max_abs"] for _, m in rs)),
            "bias": float(np.mean([m["bias"] for _, m in rs])),
            "case_mae_median": float(np.median(maes)),
            "case_mae_p95": float(np.percentile(maes, 95)),
            "worst_case": case_meta[worst[0]]["case"],
            "worst_case_mae": float(worst[1]["mae"]),
            "paired_win_tie_loss": list(wtl),
            "changed_rows_total": int(sum(m["changed_rows"] for _, m in rs)),
            "max_changed_rows": int(max(m["changed_rows"] for _, m in rs)),
        }
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["dev", "full"])
    ap.add_argument("--freeze", default="reports/freeze.json")
    args = ap.parse_args()
    t0 = time.time()
    raw, meta = FP8.load_cases()
    if args.mode == "dev":
        rows_raw, stats = MM.eval_all(raw, 152, with_stats=True)
        devagg = aggregate(rows_raw, meta)
        cfg = json.loads((ROOT / "scripts/phase4b_config.json").read_text())
        freeze = {
            "phase": "4B",
            "status": "frozen_before_fresh_evaluation",
            "created_local": time.strftime("%Y-%m-%d %H:%M:%S"),
            "dataset": {"dev_cases": 152, "fresh_cases": 48, "total_cases": 200,
                        "order": "old qkv.npy+cases.csv idx0..151 then fresh.npy+fresh.csv idx152..199",
                        "dev_split_values": sorted(set(meta[i]["split"] for i in range(152))),
                        "fresh_split_values": sorted(set(meta[i]["split"] for i in range(152, 200)))},
            "frozen_files": {
                "model/fp8_model.py": sha(ROOT / "model/fp8_model.py"),
                "model/matrix_model.py": sha(ROOT / "model/matrix_model.py"),
                "scripts/phase4b_config.json": sha(ROOT / "scripts/phase4b_config.json"),
                "scripts/matrix4b.py": sha(ROOT / "scripts/matrix4b.py"),
                "handoff/qa4b/digests.json": sha(ROOT / "handoff/qa4b/digests.json"),
                "handoff/qa4b/qkv.npy": sha(ROOT / "handoff/qa4b/qkv.npy"),
                "handoff/qa4b/fresh.npy": sha(ROOT / "handoff/qa4b/fresh.npy"),
                "handoff/qa4b/cases.csv": sha(ROOT / "handoff/qa4b/cases.csv"),
                "handoff/qa4b/fresh.csv": sha(ROOT / "handoff/qa4b/fresh.csv"),
            },
            "configs": MM.CONFIGS,
            "metrics": ["mae", "rmse", "max_abs", "bias", "changed_rows"],
            "selection_hypotheses": cfg["selection_hypotheses"],
            "rtl_interface": cfg["rtl_interface"],
            "clamp_counts_dev": {c: stats.get(c) for c in MM.CONFIGS if c in stats},
            "dev_summary": devagg,
            "note": "Model/config/RTL interface frozen on old 152 only; fresh 48 is visible holdout, not blind. No post-fresh config changes allowed.",
        }
        fp = ROOT / args.freeze
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(json.dumps(freeze, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"mode": "dev", "cases": 152, "rows": len(rows_raw), "freeze": args.freeze,
                          "freeze_sha": sha(fp), "elapsed_s": round(time.time() - t0, 2)}, indent=2))
        return 0
    fz = ROOT / args.freeze
    if not fz.is_file():
        raise SystemExit("freeze.json missing; run dev mode first")
    rows_raw, stats = MM.eval_all(raw, None, with_stats=True)
    out_rows = []
    for cfg, i, m in rows_raw:
        md = meta[i]
        out_rows.append([cfg, md["case"], md["group"], md["split"],
                         f"{m['mae']:.17g}", f"{m['rmse']:.17g}", f"{m['max_abs']:.17g}",
                         f"{m['bias']:.17g}", m["changed_rows"]])
    header = ["config", "case", "group", "split", "mae", "rmse", "max_abs", "bias", "changed_rows"]
    write_csv(ROOT / "results" / "matrix.csv", header, out_rows)
    fullagg = {}
    scopes = [("old152", set(range(0, 152))), ("fresh48", set(range(152, 200))),
              ("all200", set(range(0, 200)))]
    scopes += [(f"group:{g}", {i for i in range(200) if meta[i]["group"] == g})
               for g in sorted(set(m["group"] for m in meta))]
    for scope_name, idxset in scopes:
        rs = [(cfg, i, m) for cfg, i, m in rows_raw if i in idxset]
        ref_by_i = {i: m for cfg, i, m in rs if cfg == "REF"}
        scope_agg = {}
        for c in MM.CONFIGS:
            sub = [(i, m) for cfg, i, m in rs if cfg == c]
            if not sub:
                continue
            maes = np.array([m["mae"] for _, m in sub])
            worst = max(sub, key=lambda t: t[1]["mae"])
            if c == "REF":
                wtl = [0, len(sub), 0]
            else:
                wins = sum(1 for i, m in sub if m["mae"] < ref_by_i[i]["mae"] - 1e-15)
                losses = sum(1 for i, m in sub if m["mae"] > ref_by_i[i]["mae"] + 1e-15)
                wtl = [wins, len(sub) - wins - losses, losses]
            scope_agg[c] = {
                "n_cases": len(sub), "n_outputs": len(sub) * 512,
                "mae": float(maes.mean()),
                "rmse": float(np.sqrt(np.mean([m["rmse"] ** 2 for _, m in sub]))),
                "max_abs": float(max(m["max_abs"] for _, m in sub)),
                "bias": float(np.mean([m["bias"] for _, m in sub])),
                "case_mae_median": float(np.median(maes)),
                "case_mae_p95": float(np.percentile(maes, 95)),
                "worst_case": meta[worst[0]]["case"],
                "worst_case_mae": float(worst[1]["mae"]),
                "paired_win_tie_loss": wtl,
                "changed_rows_sum": int(sum(m["changed_rows"] for _, m in sub)),
                "changed_rows_rate": float(sum(m["changed_rows"] for _, m in sub) / (len(sub) * 16.0)),
            }
        fullagg[scope_name] = scope_agg
    (ROOT / "reports" / "summary4b.json").write_text(
        json.dumps({"scopes": fullagg, "clamp_counts_full": {c: stats.get(c) for c in MM.CONFIGS if c in stats},
                    "freeze_sha": sha(fz), "elapsed_s": round(time.time() - t0, 2)},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"mode": "full", "rows": len(out_rows), "freeze_sha": sha(fz),
                      "elapsed_s": round(time.time() - t0, 2)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
