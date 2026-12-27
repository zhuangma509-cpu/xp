"""Resolve project RTL, checking pinned bytes before use. Never modify a source checkout."""
import argparse
import hashlib
import json
import shlex
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REL = ROOT / "05_独立评测与选型/02_工程可靠性"
RTL = REL / "rtl"
V4 = ROOT.parent / "代码与实验材料/FlashAttention_Code"
HIST = V4 / "01_Verilog_HDL/main/rtl"
XDC = V4 / "03_Evidence/phase36_physical/runs/physical/V4-RH_base2_10ns/design.xdc"
CORES = json.loads((RTL / "candidates.json").read_text())
PLAN = json.loads((REL / "physical/plan.json").read_text())
CATALOG = json.loads((ROOT / "open/sources.json").read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(blob, expected, origin):
    if sha(blob) != expected:
        raise ValueError(f"Unexpected file identity for {origin}")
    return blob


def source(tag):
    entry = CATALOG["blobs"][tag]
    if "history" in entry:
        path = HIST / entry["history"]
        blob = checked(path.read_bytes(), entry["old_sha256"], path)
        if entry.get("lf"):
            blob = blob.replace(b"\r\n", b"\n")
        if entry.get("sync_reset"):
            # Only the two sequential processes identified in the baseline revision.
            blob = blob.replace(b" or negedge rst_n", b"", 2)
    else:
        path = ROOT / entry["source"]
        blob = path.read_bytes()
    return checked(blob, tag, path)


def files(design):
    table = CATALOG["designs"][design]
    manifest = checked((ROOT / design / "synth.f").read_bytes(), table["synth_f"], design)
    order = manifest.decode().splitlines()
    hashes = table["rtl"]
    if order != list(hashes) or len(order) != 9:
        raise ValueError(design)
    result = {"synth.f": manifest}
    for f in order:
        if list(Path(f).parts) != ["rtl", Path(f).name] or Path(f).suffix not in (".v", ".sv"):
            raise ValueError(f)
        local = ROOT / design / f
        result[f] = checked(local.read_bytes(), hashes[f], local) if local.exists() else source(hashes[f])
    tag = sha(b"".join(bytes.fromhex(s) for s in hashes.values()))
    if tag != table["nine"]:
        raise ValueError(design)
    return result


def core_files(name):
    row = CORES[name]
    table = CATALOG["designs"][row["design"]]
    if (row["rtl_sha256"], row["sources"], row["synth_f_sha256"]) != (
            table["nine"], table["rtl"], table["synth_f"]):
        raise ValueError(name)
    return files(row["design"])


def point_files(point):
    job = next(j for j in PLAN["jobs"] if j["designated"] and j["point"] == point)
    name, scope, t = job["core"], job["scope"], job["period"]
    result = core_files(name)
    if CORES[name]["rtl_sha256"] != PLAN["cores"][name]["nine"]:
        raise ValueError(point)
    if scope != "bare":
        info = PLAN["shells"][scope]
        result["shell.sv"] = checked((ROOT / info["src"]).read_bytes(), info["sha256"], scope)
    baseline = checked(XDC.read_bytes(), "a75855ae248054f2ede1344370b91ff0d90d6eb27e09b47b8a2aad805f3c072a", XDC)
    patch = baseline.replace(b"-period 10.000", f'-period {job["ns"]:.3f}'.encode())
    result["design.xdc"] = checked(patch, PLAN["constraints"][t]["sha256"], t)
    result["impl.tcl"] = (REL / "physical/impl.tcl").read_bytes()
    return job, result


def write(directory, contents):
    directory.mkdir(parents=True, exist_ok=False)
    for file, blob in contents.items():
        path = directory / file
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as stream:
            stream.write(blob)


def main():
    points = [j["point"] for j in PLAN["jobs"] if j["designated"]]
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--core", choices=CORES)
    action.add_argument("--point", choices=points)
    action.add_argument("--design", help="historical design path from open/sources.json")
    parser.add_argument("--out", type=Path, help="new directory for resolved input files")
    args = parser.parse_args()
    if args.check:
        for name in CORES:
            core_files(name)
        for design in CATALOG["designs"]:
            files(design)
        for point in points:
            point_files(point)
        print(f'PASS sources candidates={len(CORES)} designs={len(CATALOG["designs"])} points={len(points)}')
        return
    if not args.out:
        parser.error("specify a new --out directory")
    if args.point:
        job, contents = point_files(args.point)
        write(args.out, contents)
        print("Prepared inputs only. Optional command from the new directory")
        print(shlex.join(job["cmd"]))
    else:
        write(args.out, core_files(args.core) if args.core else files(args.design))
        print("Prepared nine RTL files and synth.f", args.out)


if __name__ == "__main__":
    main()
