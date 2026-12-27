"""Paired 1200-frame experiments. Use python3 -B, with the project environment."""
import argparse
import csv
import json
import sys
import hashlib
from pathlib import Path
import numpy as np
from arithmetic import (base2, block_pv, high, limited_dot, online, probability_e4, quantize,
                        ref, scaled, score, ue8)
from public_qk import ROOT, exact_public


def write_csv(path, rows):
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)),
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def errstats(err, ix, prefix):
    e = err[ix]
    a = np.abs(e)
    f, r, c = np.unravel_index(a.argmax(), a.shape)
    return {prefix+"_"+key: v for key, v in dict(
        mae=a.mean(), rmse=np.sqrt(np.mean(e*e)), bias=e.mean(),
        p99=np.quantile(a, .99, method="higher"), maximum=a[f,r,c],
        id=ix[f], row=r, col=c).items()}


def metrics(y, out, real, target, ids):
    res = ref.metrics(out[ids], real[ids], target[ids], ids)
    res["fraction"] = res["diff"] / res["words"]
    res.update(errstats(y-real, ids, "pre"))
    return res


def special_cases(dest):
    cases = [
        ("zero", [0., -0.]), ("nan", [np.nan, 8.]), ("inf", [np.inf, -5.]),
        ("neg_inf", [-np.inf, 3.]), ("max_tie", [464., 1.]),
        ("over_tie", [464.125, 1.]), ("outlier", [255.99609375, 1/256, 2/256, 3/256]),
        ("range_loss", [2.**-150, -2.**-140, 2.**-136]),
        ("large", [2.**150, -2.**149, 1.])]
    a = np.zeros((len(cases), 32))
    for row, (_, values) in zip(a, cases):
        row[:len(values)] = values
    rows = []
    for policy in ("mx0", "mx1"):
        s, c, d, sat = scaled(a, policy)
        b = ue8(s).ravel()
        assert b[0] == 0x7f and (b[1:4] == 0xff).all() and np.isnan(d[1:4]).all()
        assert b[4] == 127 and c[4, 0] == 126 and not sat[4, 0]
        assert b[5] == 127 + int(policy == "mx1")
        assert sat[5, 0] == (policy == "mx0") and b[-2] == 0 and b[-1] == 254
        for i, (kind, values) in enumerate(cases):
            rows.append(dict(policy=policy, case=kind, input_prefix=str(values),
                             ue8m0=f"{b[i]:02x}", scale=s[i,0], bytes=c[i].tobytes().hex(),
                             decoded_prefix=str(d[i,:len(values)].tolist()), sat_n=sat[i].sum()))
    write_csv(dest/"special.csv", rows)


def stage_info(original, x, s, s_ref):
    """Input, score and peak perturbation diagnostics, including ties."""
    d = np.abs(x-original)
    m, m0 = s.max(-1, keepdims=True), s_ref.max(-1, keepdims=True)
    peak_new, peak_old = s == m, s_ref == m0
    diff = np.abs(s-s_ref)
    p, p0 = np.exp(s-m), np.exp(s_ref-m0)
    tv = .5*np.abs(p/p.sum(-1, keepdims=True)-p0/p0.sum(-1, keepdims=True)).sum(-1)
    return dict(q_mae=d[:,0].mean(), k_mae=d[:,1].mean(), v_mae=d[:,2].mean(),
                q_max=d[:,0].max(), k_max=d[:,1].max(), v_max=d[:,2].max(),
                score_mae=diff.mean(), score_max=diff.max(),
                first_argmax_change=(s.argmax(-1) != s_ref.argmax(-1)).sum(),
                peak_set_change=(peak_new != peak_old).any(-1).sum(),
                disjoint_peak=(~(peak_new & peak_old).any(-1)).sum(),
                tv_mae=tv.mean(), tv_max=tv.max())


def trace(s, v, f, i, j):
    row = s[f,i]
    w = np.exp(row - row.max())
    m0 = float(row[:8].max())
    a = float(np.exp(m0-row.max()))
    p0, p1 = np.exp(row[:8]-m0), w[8:]
    u = v[f,:,j]
    d0, d1 = p0.sum(), p1.sum()
    u0, u1 = p0@u[:8], p1@u[8:]
    return dict(score=row.tolist(), gap=(row.max()-row).tolist(), peak=np.flatnonzero(
        row==row.max()).tolist(), p=(w/w.sum()).tolist(), v=u.tolist(), m0=m0,
        m=float(row.max()), alpha=a, D0=d0, D1=d1, U0=u0, U1=u1,
        real64_online=(a*u0+u1)/(a*d0+d1))


def source_hashes(dest):
    files = [*Path(__file__).resolve().parent.glob("*.py"), ROOT/"common/golden/reference.py",
             ROOT/"common/baseline/fa350/integer.py", ROOT/"common/baseline/fa350/data/qkv.u16be.gz",
             ROOT/"common/baseline/fa350/data/vectors.csv", ROOT/"common/baseline/fa350/SHA256SUMS"]
    with (dest/"sources.sha256").open("x") as f:
        for path in sorted(files):
            print(hashlib.sha256(path.read_bytes()).hexdigest(), path.relative_to(ROOT), sep="  ", file=f)


def run(dest):
    if not __debug__:
        raise RuntimeError("do not use -O")
    print("python", sys.version, "numpy", np.__version__, "seed=none; fixed public archive only")
    dest.mkdir(parents=True, exist_ok=True)
    (dest/"raw").mkdir()
    source_hashes(dest)
    special_cases(dest)
    x, meta = ref.public()
    n = len(x)
    unique = sorted(np.unique([m["sha"] for m in meta], return_index=True)[1])
    assert len(unique) == 1198 and set(range(n)) - set(unique) == {520,521}
    groups = {"teacher": [0], "all": list(range(n)), "unique": unique}
    for f, row in enumerate(meta):
        groups.setdefault("suite_"+row["suite"], []).append(f)
    groups = {k:np.array(v) for k,v in groups.items()}
    real, target = ref.mathematical(x)
    common_int = ref.integer(x, "base2")
    assert all(ref.sha(a.astype(">u2").tobytes()) == row["base2"]
               for a, row in zip(common_int, meta))
    assert ref.sha(common_int.astype(">u2").tobytes()) == (
        "01fa8c9b463fb209c70a79d7c58aba5710a5ecf42b1fc2ee5bb49435c3987d89")
    original = x/256
    e4codes, dots = exact_public(x)
    e4 = quantize(original)[1]
    s4 = score(e4[:,0], e4[:,1])
    assert np.array_equal(dots, s4 * 2**18)
    assert (dest/"qkv.u8").read_bytes() == e4codes.tobytes()
    assert (dest/"qk_q18.i64be").read_bytes() == dots.astype(">i8").tobytes()
    s0 = score(original[:,0], original[:,1])
    assert np.array_equal(s0*65536, x[:,0] @ x[:,1].swapaxes(1,2))
    errors, diags, pairs, traces = [], [], [], {}
    references = {}
    def case(name, a, engine="high", prev=None, extra=None, s=None):
        q, k, v = a.transpose(1, 0, 2, 3)
        if s is None:
            s = score(q, k)
        if engine == "high":
            y, out, stats = high(s, v)
        elif engine == "base2":
            y, out, stats = base2(s, v)
        elif engine in ("block_p", "block_pd"):
            (y, out, stats), _ = block_pv(s, v, engine == "block_pd")
        elif engine in ("p8", "mxpv"):
            y, out, stats = probability_e4(s, v, engine == "mxpv")
        elif engine in ("online16", "online32"):
            y, out, stats = online(s, v, np.float16 if engine == "online16" else np.float32)
        else:
            raise ValueError(engine)
        assert np.isfinite(y).all() and 0 <= out.min() <= out.max() <= 65535
        if name == "ideal":
            assert np.array_equal(real, y) and np.array_equal(target, out)
        if name == "fix_base2":
            assert np.array_equal(common_int, out)
        diag = stage_info(original, a, s, s0)
        diags.append(dict(case=name, engine=engine, **diag, **stats, **(extra or {}),
                          sha256_u16be=ref.sha(out.astype(">u2").tobytes())))
        for group, ids in groups.items():
            errors.append(dict(case=name, group=group, **metrics(y, out, real, target, ids)))
        row = next(r for r in errors[-len(groups):] if r["group"] == "all")
        f, i, j = (int(row["code_"+key]) for key in ("id", "row", "col"))
        traces[name] = dict(id=f, row=i, col=j, target=int(target[f,i,j]), got=int(out[f,i,j]),
                            unrounded=float(y[f,i,j]), source=trace(s0,original[:,2],f,i,j),
                            input_score_effect=trace(s,v,f,i,j))
        print(name, "MAE", round(row["code_mae"], 6), "max", row["code_maximum"],
              "at", (f,i,j), "diff", row["diff"], "clamped", stats["clamped"], flush=True)
        np.savez_compressed(dest/"raw"/(name+".npz"), pre=y, out=out.astype(np.uint16))
        if prev:
            py, po = references[prev]
            for group in ("teacher", "all", "unique"):
                ids = groups[group]
                delta = out.astype(np.int64)-po
                pairs.append(dict(case=name, compared_to=prev, group=group,
                                  diff=int((delta[ids]!=0).sum()),
                                  **errstats(delta,ids,"code"), **errstats(y-py,ids,"pre")))
        if name in ("ideal","e4_qkv","e4_qk","e4_v","fp16_qkv","mx0","mx0_col",
                    "e4_qkv_dot32", "e4_qkv_prod16", "fp16_qkv_prod16"):
            references[name] = (y, out)

    case("ideal", original)
    case("fix_base2", original, "base2", "ideal")
    fp16 = original.astype(np.float16).astype(np.float64)
    case("fp16_qkv", fp16, prev="ideal")
    case("e5_qkv", quantize(original, "e5")[1], prev="ideal")
    for mask in ("q", "k", "v", "qk", "qv", "kv", "qkv"):
        a = np.where(np.array([c in mask for c in "qkv"])[None,:,None,None], e4, original)
        name = "e4_"+mask
        case(name, a, prev="ideal")
        if mask in ("qk", "v", "qkv"):
            case(name+"_base2", a, "base2", name)
    for typ, a in (("e4",e4), ("fp16",fp16)):
        modes = [("dot32",np.float32,np.float32), ("prod16",np.float16,np.float64),
                 ("acc16",np.float64,np.float16), ("sat16",np.float16,np.float16)]
        for mode, ptype, atype in modes:
            s, count = limited_dot(a[:,0], a[:,1], ptype, atype)
            exact = score(a[:,0], a[:,1])
            prefix = typ+"_qkv"
            count.update(dot_mae=np.abs(s-exact).mean(), dot_max=np.abs(s-exact).max(),
                         dot_diff=(s!=exact).sum())
            case(prefix+"_"+mode, a, prev=prefix+("_prod16" if mode == "sat16" else ""),
                 extra=count, s=s)
            if typ=="e4" and mode=="dot32":
                case(prefix+"_f32", a, "online32", prefix+"_dot32", s=s)
    case("e4_block_p", e4, "block_p", "e4_qkv")
    case("e4_block_pd", e4, "block_pd", "e4_qkv")
    case("e4_p", original, "p8", "ideal")
    case("e4_qkv_p", e4, "p8", "e4_qkv")
    case("e4_qkv_online16", e4, "online16", "e4_qkv")
    case("e4_qkv_online32", e4, "online32", "e4_qkv")
    case("uq_online16", original, "online16", "ideal")
    case("uq_online32", original, "online32", "ideal")
    for policy in ("tensor0", "tensor64", "row64", "mx0", "mx1"):
        scale, code, val, sat = scaled(original, policy)
        info = dict(q_sat=sat[:,0].sum(), k_sat=sat[:,1].sum(), v_sat=sat[:,2].sum(),
                    total_sat=sat.sum(), saturated_groups=sat.any(
                        (-2,-1) if policy.startswith("tensor") else -1).sum(),
                    scale_min=scale.min(), scale_max=scale.max())
        if policy == "mx1":
            assert np.array_equal(val, e4)
            assert np.array_equal(references["e4_qkv"][1], high(s4,val[:,2])[1])
        case(policy, val, prev="e4_qkv", extra=info)
        if policy != "mx0":
            continue
        # Same Q/K, but V transposed and zero-padded to 32 per channel.
        padded = np.pad(original[:,2].swapaxes(-1,-2), ((0,0),(0,0),(0,16)))
        vs, vc, vd, vsat = scaled(padded, "mx0")
        col = val.copy()
        col[:,2] = vd[:, :, :16].swapaxes(-1,-2)
        case("mx0_col", col, prev="mx0", extra=dict(v_sat=vsat.sum()))
        # Feed original V to make the 16 -> 32 padding, scaling and rounding explicit.
        # The recorded V diagnostics must describe the actually decoded column layout.
        check = probability_e4(score(col[:,0], col[:,1]), original[:,2], True)
        again = probability_e4(score(col[:,0], col[:,1]), col[:,2], True)
        assert np.array_equal(check[0], again[0])
        case("mx0_pv", col, "mxpv", "mx0_col")
    write_csv(dest/"metrics.csv", errors)
    write_csv(dest/"diagnostics.csv", diags)
    write_csv(dest/"paired.csv", pairs)
    (dest/"worst.json").write_text(json.dumps(traces, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
    assert len(errors) == len(diags)*17 and len(pairs) == (len(diags)-1)*3
    print("PASS", len(diags), "cases", len(errors), "metric rows", len(pairs), "paired rows")
    print("80/112 decimal precision near checks, unique=1198, public=1200, IDs=0..1199")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    run(p.parse_args().dest)
