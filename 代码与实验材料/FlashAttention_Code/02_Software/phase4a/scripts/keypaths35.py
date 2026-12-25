#!/usr/bin/env python3
"""Extract actual worst setup/hold paths across synthesis/opt/place/route for key-path report."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHYS = ROOT / "runs" / "physical"
OUT_CSV = ROOT / "reports" / "key_paths.csv"
OUT_MD = ROOT / "reports" / "key_path_comparison.md"


def get_stage(res: dict, st: str, key: str, default=None):
    v = res.get(f"{st}_timing", {}).get(key)
    return default if v is None else v


def main():
    rows = []
    for sp in sorted(PHYS.glob("*/summary.json")):
        try:
            res = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if "version" not in res or "stages" not in res:
            continue
        base = {k: res.get(k) for k in ("id", "version", "exp", "prefetch", "cross", "period_ns")}
        for st in ("synth", "opt", "place", "route"):
            t = res.get(f"{st}_timing", {})
            if not t:
                continue
            rows.append({
                **base, "stage": st,
                "stage_status": res.get("stage_status_raw", {}).get(st, ""),
                "wns_ns": t.get("wns_ns", ""), "tns_ns": t.get("tns_ns", ""),
                "setup_fail": t.get("setup_fail", ""), "setup_total": t.get("setup_total", ""),
                "whs_ns": t.get("whs_ns", ""), "ths_ns": t.get("ths_ns", ""),
                "hold_fail": t.get("hold_fail", ""), "hold_total": t.get("hold_total", ""),
                "wpws_ns": t.get("wpws_ns", ""), "pw_fail": t.get("pw_fail", ""),
                "setup_slack_ns": t.get("setup_slack_ns", ""),
                "setup_from": t.get("setup_from", ""), "setup_to": t.get("setup_to", ""),
                "setup_levels": t.get("setup_levels", ""),
                "setup_data_delay_ns": t.get("setup_data_delay_ns", ""),
                "setup_logic_delay_ns": t.get("setup_logic_delay_ns", ""),
                "setup_logic_pct": t.get("setup_logic_pct", ""),
                "setup_route_delay_ns": t.get("setup_route_delay_ns", ""),
                "setup_route_pct": t.get("setup_route_pct", ""),
                "hold_slack_ns": t.get("hold_slack_ns", ""),
                "hold_from": t.get("hold_from", ""), "hold_to": t.get("hold_to", ""),
                "hold_levels": t.get("hold_levels", ""),
                "route_complete": res.get("route_complete", ""),
                "route_timing_met": res.get("route_timing_met", ""),
                "run_path": sp.parent.relative_to(ROOT).as_posix(),
            })
    if not rows:
        print("no physical summaries found")
        return
    fields = list(rows[0].keys())
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    # Markdown concise route/synth comparison ordered by experiment id and stage.
    md = ["# 关键路径实测对比（由 Vivado 报告自动抽取）", "",
          "数据直接来自 `runs/physical/<exp>/<stage>_timing.rpt` 的首条最差 setup/hold 路径与 `summary.json`。WNS/WHS 单位 ns；逻辑/布线延迟占比按四舍五入原值。", ""]
    for mode_label, exp_filter in [("LUT", 0), ("BASE2", 1)]:
        md += [f"## {mode_label} 模式", "",
               "| 实验 | 周期(ns) | 阶段 | WNS | WHS | 最差 Setup 起点 → 终点 | 级数 | 逻辑/布线(ns, 占比) |", "|---|---:|---|---:|---:|---|---:|---|"]
        for r in rows:
            if int(r["exp"]) != exp_filter or r["stage"] not in ("synth", "opt", "place", "route"):
                continue
            if not str(r["stage_status"]).upper() == "OK":
                continue
            path = f"{r['setup_from']} → {r['setup_to']}" if r["setup_from"] else "(无路径)"
            delays = ""
            if r["setup_data_delay_ns"] != "":
                delays = (f"{r['setup_logic_delay_ns']} ({r['setup_logic_pct']}%) / "
                          f"{r['setup_route_delay_ns']} ({r['setup_route_pct']}%)")
            md.append(f"| {r['id']} | {r['period_ns']} | {r['stage']} | {r['wns_ns']} | {r['whs_ns']} | {path} | {r['setup_levels']} | {delays} |")
        md.append("")
    md += ["完整各阶段（含 opt/place）字段见 `reports/key_paths.csv`；逐项报告文本见 `runs/physical/<exp>/{synth,opt,place,route}_timing.rpt`。", ""]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {OUT_CSV} rows={len(rows)}")
    print(f"wrote {OUT_MD}")


if __name__ == "__main__":
    main()
