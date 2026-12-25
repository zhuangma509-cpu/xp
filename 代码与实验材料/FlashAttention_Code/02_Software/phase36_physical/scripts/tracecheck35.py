#!/usr/bin/env python3
"""Ordered stream checker for Phase-3.5 VPU/backend traces.

reference/tracecheck.py only compares event multisets (cycle stripped).  This
checker keeps that multiset comparison, adds per-class counts and first-diff
context, and checks the ordering dependencies that a valid stream must obey.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_COUNTS = OrderedDict([
    ("QK", 32), ("SM", 32), ("PV", 128), ("D", 2),
    ("INV", 2), ("MG", 64), ("CORR", 64),
])
KEY_N = {"QK": 3, "SM": 3, "PV": 4, "D": 1, "INV": 1, "MG": 3, "CORR": 3}


def sha256_file(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def parse_trace(path):
    events = []
    errors = []
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        w = line.split()
        tag = w[0]
        if tag not in KEY_N:
            errors.append(f"line {lineno}: unknown tag {tag!r}")
            continue
        if len(w) < 2 + KEY_N[tag]:
            errors.append(f"line {lineno}: short line for {tag}: {line!r}")
            continue
        try:
            cyc = int(w[1], 10)
            key = tuple(int(x, 10) for x in w[2:2 + KEY_N[tag]])
        except ValueError as exc:
            errors.append(f"line {lineno}: non-decimal field: {exc}")
            continue
        events.append({
            "idx": len(events),
            "lineno": lineno,
            "cycle": cyc,
            "tag": tag,
            "key": key,
            "proj": (tag,) + tuple(w[2:]),
            "raw": line,
        })
    return events, errors


def class_counts(events):
    c = Counter(e["tag"] for e in events)
    return OrderedDict((k, c.get(k, 0)) for k in EXPECTED_COUNTS)


def expected_order_keys():
    qk = [(qb, kb, row) for qb in (0, 1) for kb in (0, 1) for row in range(8)]
    sm = list(qk)
    pv = [(qb, kb, f, row) for qb in (0, 1) for kb in (0, 1)
          for f in range(4) for row in range(8)]
    mg = [(qb, f, row) for qb in (0, 1) for f in range(4) for row in range(8)]
    corr = list(mg)
    return {"QK": qk, "SM": sm, "PV": pv, "MG": mg, "CORR": corr,
            "D": [(0,), (1,)], "INV": [(0,), (1,)]}


def check_order(events):
    out = OrderedDict()
    exp = expected_order_keys()
    for tag in ("QK", "SM", "PV", "D", "INV", "MG", "CORR"):
        actual = [e["key"] for e in events if e["tag"] == tag]
        want = exp[tag]
        out[tag] = OrderedDict(actual=len(actual), expected=len(want),
                               exact=actual == want)
        if actual != want:
            first = None
            for i in range(max(len(actual), len(want))):
                a = actual[i] if i < len(actual) else None
                b = want[i] if i < len(want) else None
                if a != b:
                    ev = [e for e in events if e["tag"] == tag]
                    ctx = ev[i] if i < len(ev) else None
                    first = {"index_in_class": i, "actual": a, "expected": b,
                             "cycle": ctx["cycle"] if ctx else None,
                             "raw": ctx["raw"] if ctx else None}
                    break
            out[tag]["first_mismatch"] = first
    return out


def check_dependencies(events):
    fails = []
    checks = 0

    def by_key(tag, key):
        for e in events:
            if e["tag"] == tag and e["key"] == key:
                return e
        return None

    def before(a, b, rule):
        nonlocal checks
        checks += 1
        if a is None or b is None:
            fails.append({"rule": rule, "error": "missing event",
                          "a": a["raw"] if a else None,
                          "b": b["raw"] if b else None})
            return
        if not (a["idx"] < b["idx"] and a["cycle"] <= b["cycle"]):
            fails.append({"rule": rule, "error": "ordering violated",
                          "a_cycle": a["cycle"], "b_cycle": b["cycle"],
                          "a_idx": a["idx"], "b_idx": b["idx"],
                          "a": a["raw"], "b": b["raw"]})

    tag_events = {t: [e for e in events if e["tag"] == t]
                  for t in EXPECTED_COUNTS}

    for qb in (0, 1):
        for kb in (0, 1):
            for row in range(8):
                before(by_key("QK", (qb, kb, row)),
                       by_key("SM", (qb, kb, row)),
                       f"QK({qb},{kb},{row}) < SM same row")
            qk_blk = [e for e in tag_events["QK"]
                      if e["key"][:2] == (qb, kb)]
            sm_blk = [e for e in tag_events["SM"]
                      if e["key"][:2] == (qb, kb)]
            pv_blk = [e for e in tag_events["PV"]
                      if e["key"][:2] == (qb, kb)]
            if not (qk_blk and sm_blk and pv_blk):
                fails.append({"rule": f"block({qb},{kb}) presence",
                              "error": "empty block stream"})
                continue
            before(qk_blk[-1], sm_blk[0],
                   f"all QK({qb},{kb}) < first SM same block")
            before(sm_blk[-1], pv_blk[0],
                   f"all SM({qb},{kb}) < first PV same block")

        sm_qb = [e for e in tag_events["SM"] if e["key"][0] == qb]
        pv_b0 = [e for e in tag_events["PV"]
                 if e["key"][0] == qb and e["key"][1] == 0]
        pv_b1 = [e for e in tag_events["PV"]
                 if e["key"][0] == qb and e["key"][1] == 1]
        mg_qb = [e for e in tag_events["MG"] if e["key"][0] == qb]
        corr_qb = [e for e in tag_events["CORR"] if e["key"][0] == qb]
        D = by_key("D", (qb,))
        INV = by_key("INV", (qb,))

        if sm_qb:
            before(sm_qb[-1], D, f"all SM({qb}) < D({qb})")
        if pv_b0:
            before(pv_b0[-1], D, f"all PV block0({qb}) < D({qb})")
        if pv_b1:
            before(D, pv_b1[0], f"D({qb}) < first PV block1({qb})")
        before(D, INV, f"D({qb}) < INV({qb})")
        if corr_qb and INV is not None:
            before(INV, corr_qb[0], f"INV({qb}) < first CORR({qb})")
        if mg_qb and corr_qb:
            before(mg_qb[-1], corr_qb[0], f"all MG({qb}) < first CORR({qb})")

        for f in range(4):
            for row in range(8):
                pv = by_key("PV", (qb, 1, f, row))
                mg = by_key("MG", (qb, f, row))
                corr = by_key("CORR", (qb, f, row))
                before(pv, mg, f"PV({qb},1,{f},{row}) < MG same slot")
                before(mg, corr, f"MG({qb},{f},{row}) < CORR same slot")

    # Groups are emitted sequentially: all qb0 work precedes qb1 work.
    qb0 = [e for e in events if e["key"][0] == 0]
    qb1 = [e for e in events if e["key"][0] == 1]
    if qb0 and qb1:
        before(qb0[-1], qb1[0], "all Query-group 0 events < first group 1 event")

    return OrderedDict(checks=checks, passed=len(fails) == 0, failures=fails[:20])


def check_summary(summary_path, events):
    kv = {}
    for line in Path(summary_path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    out = OrderedDict(path=str(summary_path), fields=kv)
    fails = []
    if kv.get("status") != "PASS":
        fails.append("summary status != PASS")
    if kv.get("errors_total", "0") != "0":
        fails.append("errors_total != 0")
    if kv.get("mismatches", "0") != "0":
        fails.append("mismatches != 0")
    if kv.get("writes", "0") != "64":
        fails.append("writes != 64")
    try:
        done_cycle = int(kv["done_cycle"])
        last_write = int(kv["last_write_cycle"])
        first_write = int(kv["first_write_cycle"])
    except (KeyError, ValueError) as exc:
        fails.append(f"missing summary timing field: {exc}")
    else:
        out["first_write_cycle"] = first_write
        out["last_write_cycle"] = last_write
        out["done_cycle"] = done_cycle
        if not (first_write <= last_write < done_cycle):
            fails.append("write timing not before done")
        if kv.get("post_done_wr", "0") != "0":
            fails.append("post_done_wr != 0")
    if events:
        max_cycle = max(e["cycle"] for e in events)
        out["max_trace_cycle"] = max_cycle
        if "done_cycle" in kv and max_cycle > int(kv["done_cycle"]):
            fails.append("trace event after done")
    out["checks_passed"] = not fails
    out["failures"] = fails
    return out


def compare_multiset(new_events, old_events):
    nc = Counter(e["proj"] for e in new_events)
    oc = Counter(e["proj"] for e in old_events)
    missing = oc - nc
    extra = nc - oc
    res = OrderedDict()
    res["new_events"] = len(new_events)
    res["old_events"] = len(old_events)
    res["equal"] = nc == oc
    res["missing_count"] = sum(missing.values())
    res["extra_count"] = sum(extra.values())
    res["per_class_new"] = class_counts(new_events)
    res["per_class_old"] = class_counts(old_events)
    res["missing_examples"] = [list(k) for k, _ in list(missing.items())[:5]]
    res["extra_examples"] = [list(k) for k, _ in list(extra.items())[:5]]
    first = None
    if nc != oc:
        for i, e in enumerate(new_events):
            if extra.get(e["proj"]):
                first = {"side": "new", "index": i, "line": e["raw"],
                         "cycle": e["cycle"]}
                break
        if first is None:
            first = {"side": "old", "missing": list(missing.most_common(1)[0][0])}
    res["first_difference"] = first
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--old")
    ap.add_argument("--out")
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    new_events, parse_errors = parse_trace(args.new)
    res = OrderedDict()
    res["label"] = args.label
    res["new_trace"] = str(args.new)
    res["new_trace_sha256"] = sha256_file(args.new)
    res["summary"] = str(args.summary)
    res["parse_errors"] = parse_errors
    res["counts"] = class_counts(new_events)
    res["counts_exact"] = dict(res["counts"]) == dict(EXPECTED_COUNTS)
    res["order"] = check_order(new_events)
    res["dependencies"] = check_dependencies(new_events)
    res["summary_check"] = check_summary(args.summary, new_events)
    old_ok = None
    if args.old:
        old_events, old_parse_errors = parse_trace(args.old)
        res["old_trace"] = str(args.old)
        res["old_trace_sha256"] = sha256_file(args.old)
        res["old_parse_errors"] = old_parse_errors
        res["old_counts"] = class_counts(old_events)
        old_ok = compare_multiset(new_events, old_events)
        res["multiset_vs_old"] = old_ok

    ok = (not parse_errors and res["counts_exact"]
          and all(v["exact"] for v in res["order"].values())
          and res["dependencies"]["passed"]
          and res["summary_check"]["checks_passed"]
          and (old_ok is None or (old_ok["equal"] and not res["old_parse_errors"])))
    res["status"] = "PASS" if ok else "FAIL"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
    print(f"{args.label or Path(args.new).name}: {res['status']} "
          f"events={len(new_events)} counts={dict(res['counts'])} "
          f"order_ok={all(v['exact'] for v in res['order'].values())} "
          f"dep_checks={res['dependencies']['checks']} "
          f"dep_ok={res['dependencies']['passed']} "
          f"multiset_old={None if old_ok is None else old_ok['equal']}")
    if not ok:
        if parse_errors:
            print(" parse_errors:", parse_errors[:3])
        for k, v in res["order"].items():
            if not v["exact"]:
                print(f" order[{k}] mismatch:", v["first_mismatch"])
        if not res["dependencies"]["passed"]:
            print(" dependency failures:", res["dependencies"]["failures"][:3])
        if not res["summary_check"]["checks_passed"]:
            print(" summary failures:", res["summary_check"]["failures"])
        if old_ok is not None and not old_ok["equal"]:
            print(" multiset first_difference:", old_ok["first_difference"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
