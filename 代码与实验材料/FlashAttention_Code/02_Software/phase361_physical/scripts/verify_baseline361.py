#!/usr/bin/env python3
"""Read-only verification of frozen Phase-3.6 source hashes and input/output DCP identities."""
from __future__ import annotations
import argparse, csv, hashlib, json
from pathlib import Path

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase36-root", required=True)
    ap.add_argument("--handoff-baseline", required=True)
    ap.add_argument("--input-root", required=True)
    ap.add_argument("--work-root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    p36, base = Path(a.phase36_root), Path(a.handoff_baseline)
    inp, work, out = Path(a.input_root), Path(a.work_root), Path(a.out)
    res = {"frozen": {}, "dcp_index": [], "result_dcps": []}
    frozen = []
    for line in (base / "frozen.sha256").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        want, rel = line.split(None, 1)
        fp = p36 / rel.strip()
        ok = fp.is_file()
        got = sha256_file(fp) if ok else ""
        frozen.append({"rel": rel.strip(), "exists": ok, "want": want, "got": got, "match": got == want})
    res["frozen"] = {"count": len(frozen), "match": sum(x["match"] for x in frozen),
                     "all_match": all(x["match"] for x in frozen), "rows": frozen}
    rows = list(csv.DictReader((base / "dcp_index.csv").open(encoding="utf-8-sig", newline="")))
    for r in rows:
        src = p36 / r["path"]
        local = inp / r["config_id"] / f"{r['stage']}.dcp"
        src_sha = sha256_file(src) if src.is_file() else ""
        loc_sha = sha256_file(local) if local.is_file() else ""
        entry = {
            "config_id": r["config_id"], "stage": r["stage"], "source_rel": r["path"],
            "want_sha": r["sha256"], "want_size": int(r["size_bytes"]),
            "phase36_exists": src.is_file(), "phase36_size": src.stat().st_size if src.is_file() else None,
            "phase36_sha": src_sha, "phase36_match": src_sha == r["sha256"] and (src.stat().st_size if src.is_file() else -1) == int(r["size_bytes"]),
            "local_copy_exists": local.is_file(), "local_copy_required": r["stage"] in ("opt", "place", "route"),
            "local_copy_size": local.stat().st_size if local.is_file() else None,
            "local_copy_sha": loc_sha,
            "local_copy_match": (loc_sha == r["sha256"] and (local.stat().st_size if local.is_file() else -1) == int(r["size_bytes"])) if local.is_file() else None,
        }
        res["dcp_index"].append(entry)
    for tag, cfg, meta in [
        ("A", "A_V4-RH_lut10_route_physopt_default", "A_V4-RH_lut10_route_physopt_default"),
        ("REPLAY_A", "REPLAY_A_V4-RH_lut10_route_physopt_default", "REPLAY_A_V4-RH_lut10_route_physopt_default"),
        ("E", "E_V3_lut10_route_physopt_default", "E_V3_lut10_route_physopt_default"),
        ("F", "F_V4-RH_base2_10ns_route_physopt_default", "F_V4-RH_base2_10ns_route_physopt_default"),
    ]:
        d = work / cfg
        dcp = d / "result.dcp"
        cmd = (d / "command.txt").read_text(encoding="utf-8")
        want = ""
        for ln in cmd.splitlines():
            if ln.startswith("output_sha256="):
                want = ln.split("=", 1)[1].strip()
        got = sha256_file(dcp) if dcp.is_file() else ""
        res["result_dcps"].append({
            "tag": tag, "experiment": cfg, "exists": dcp.is_file(),
            "size": dcp.stat().st_size if dcp.is_file() else None,
            "sha256": got, "want_sha256": want, "match": got == want and bool(want),
        })
    res["input_dcp_index_ok"] = all(
        r["phase36_match"] and (r["local_copy_match"] is True if r["local_copy_required"] else r["local_copy_match"] in (True, None))
        for r in res["dcp_index"])
    res["phase36_dcps_match"] = sum(1 for r in res["dcp_index"] if r["phase36_match"])
    res["local_copies_required_match"] = sum(1 for r in res["dcp_index"] if r["local_copy_required"] and r["local_copy_match"])
    res["result_dcps_ok"] = all(r["match"] for r in res["result_dcps"])
    res["all_input_dcps_untouched"] = res["input_dcp_index_ok"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "frozen": res["frozen"]["count"], "frozen_match": res["frozen"]["match"],
        "dcp_index_rows": len(res["dcp_index"]),
        "phase36_dcps_match": res["phase36_dcps_match"],
        "local_copies_required_match": res["local_copies_required_match"],
        "input_dcp_index_ok": res["input_dcp_index_ok"],
        "result_dcps": [{k: r[k] for k in ("tag", "size", "sha256", "match")} for r in res["result_dcps"]],
        "result_dcps_ok": res["result_dcps_ok"],
    }, indent=2))
    return 0 if (res["frozen"]["all_match"] and res["input_dcp_index_ok"] and res["result_dcps_ok"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
