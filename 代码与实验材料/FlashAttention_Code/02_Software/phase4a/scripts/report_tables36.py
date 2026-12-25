#!/usr/bin/env python3
"""Print Markdown tables from the final physical CSV reports (for review/README)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports"


def rows(name):
    return list(csv.DictReader((R / name).open(encoding="utf-8-sig")))


def main():
    acc = rows("physical_acceptance.csv")
    res = [r for r in rows("resources36.csv") if r["stage"] == "route"]
    ep = rows("endpoint_summary36.csv")
    cls = rows("endpoint_classes36.csv")
    grp = rows("endpoint_groups36.csv")
    dirp = rows("directed_paths36.csv")
    run = rows("run_index.csv")
    byres = {r["config_id"]: r for r in res}
    byacc = {r["config_id"]: r for r in acc}
    byep = {r["config_id"]: r for r in ep}
    print("## Acceptance")
    print("|config|ver|exp|period|strategy|pass|WNS|TNS|fail_ep|WHS|routing_err|LUT|FF|BRAM|DSP|")
    print("|---|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in acc:
        q = byres.get(r["config_id"], {})
        print(f"|{r['config_id']}|{r['version']}|{r['exp']}|{r['period_ns']}|{r['strategy']}|{r['post_route_ooc_pass']}|{r['wns_ns']}|{r['tns_ns']}|{r['setup_fail_endpoints']}|{r['whs_ns']}|{r['routing_errors']}|{q.get('lut')}|{q.get('ff')}|{q.get('bram36_equiv')}|{q.get('dsp')}|")
    print("\n## Endpoint summary")
    print("|config|rows|fail_summary|count|WNS|min_ep|wns|TNS|sum_ep|tns|")
    print("|---|---:|---:|---|---:|---:|---|---:|---:|---|")
    for r in ep:
        print(f"|{r['config_id']}|{r['endpoint_rows']}|{r['summary_setup_fail']}|{r['count_reconcile']}|{r['summary_wns_ns']}|{r['min_endpoint_slack_ns']}|{r['wns_reconcile']}|{r['summary_tns_ns']}|{r['sum_endpoint_slack_ns']}|{r['tns_reconcile']}|")
    print("\n## Endpoint classes")
    print("|config|dim|class|count|min_slack|")
    print("|---|---|---|---:|---:|")
    for r in cls:
        print(f"|{r['config_id']}|{r['dimension']}|{r['class']}|{r['count']}|{r['min_slack_ns']}|")
    print("\n## Endpoint groups")
    print("|config|endpoint|source|count|min_slack|")
    print("|---|---|---|---:|---:|")
    for r in grp:
        print(f"|{r['config_id']}|{r['endpoint_class']}|{r['source_class']}|{r['count']}|{r['min_slack_ns']}|")
    print("\n## Directed paths")
    for r in dirp:
        print(f"|{r['config_id']}|{r['report']}|{r['status']}|{r['worst_slack_ns']}|{r['source']}|{r['destination']}|")
    print("\n## Run index")
    for r in run:
        print(f"{r['config_id']}: strategy={r['strategy']} source={r['source']} build={r['build_id']} rc={r['tool_rc']} total={r['total_duration_s']} stages={r['stage_durations_s']} dcp={r['route_dcp_sha256'][:16]}")


if __name__ == "__main__":
    main()
