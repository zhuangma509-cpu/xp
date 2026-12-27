"""Materialize teacher-format Q/K/V and independent BASE2 expected.mem."""
from pathlib import Path
from hashlib import sha256
import argparse
import csv
import gzip
import re

import numpy as np

from integer import evaluate

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def verify():
    require(__debug__, "Run without Python optimization (-O)")
    for name in ["SHA256SUMS", "rtl.sha256"]:
        for line in (ROOT / name).read_text().splitlines():
            expected, rel = line.split("  ", 1)
            require(digest((ROOT / rel).read_bytes()) == expected, f"checksum mismatch: {rel}")


def read_mem(path):
    lines = path.read_text(encoding="ascii").splitlines()
    require(len(lines) == 512 and all(re.fullmatch("[0-9a-fA-F]{4}", s) for s in lines),
            f"{path}: expected 512 lines of four hexadecimal digits")
    return bytes.fromhex("".join(lines))


def mem(raw):
    return b"".join((f"{n:04x}\n".encode("ascii") for n in np.frombuffer(raw, dtype=">u2")))


def reference(raw):
    frames = np.frombuffer(raw, dtype=">u2").reshape(-1, 3, 16, 32)
    return evaluate(frames, "base2")["out"].astype(">u2").tobytes()


def inputs():
    with (DATA / "vectors.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    raw = gzip.decompress((DATA / "qkv.u16be.gz").read_bytes())
    require(len(rows) == 1200 and len(raw) == 3072 * len(rows), "invalid dataset size")
    frames = [raw[i:i+3072] for i in range(0, len(raw), 3072)]
    for i, (x, meta) in enumerate(zip(frames, rows)):
        require(int(meta["id"]) == i and digest(x) == meta["sha"], f"bad QKV id={i}")
    require(len(set(frames)) == 1198, "unexpected unique input count")
    require(frames[0] == b"".join(read_mem(DATA / "sample" / f"{key}.mem") for key in "qkv"),
            "teacher sample differs from vector 0")
    return frames, rows


def vectors(ids):
    frames, rows = inputs()
    result = {}
    unique = sorted(set(ids))
    for pos in range(0, len(unique), 64):
        group = unique[pos:pos+64]
        require(0 <= group[0] <= group[-1] < len(frames), "id out of range")
        values = reference(b"".join(frames[i] for i in group))
        for j, i in enumerate(group):
            out = values[j*1024:(j+1)*1024]
            require(digest(out) == rows[i]["base2"], f"BASE2 reference mismatch id={i}")
            if i == 0:
                require(out == read_mem(DATA / "sample/expected.mem"), "sample BASE2 changed")
            result[i] = (frames[i], out)
    return result


def write_case(path, x, y):
    path.mkdir(parents=True, exist_ok=False)
    for j, name in enumerate("qkv"):
        (path / f"{name}.mem").write_bytes(mem(x[1024*j:1024*(j+1)]))
    (path / "expected.mem").write_bytes(mem(y))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group()
    src.add_argument("--id", type=int, default=0, help="archived id 0 to 1199 (default 0)")
    src.add_argument("--input", type=Path, help="directory containing q.mem, k.mem and v.mem")
    src.add_argument("--seed", type=int, help="new random frame, PCG64, QKV codes 0 to 511")
    p.add_argument("--out", type=Path, required=True, help="new directory")
    args = p.parse_args()
    verify()
    if args.input is not None:
        x = b"".join(read_mem(args.input / f"{k}.mem") for k in "qkv")
        y = reference(x)
    elif args.seed is not None:
        rng = np.random.Generator(np.random.PCG64(args.seed))
        x = rng.integers(0, 512, size=1536, dtype=np.uint16).astype(">u2").tobytes()
        y = reference(x)
    else:
        x, y = vectors([args.id])[args.id]
    write_case(args.out, x, y)
    print(f"BASE2 QKV={digest(x)} output={digest(y)} words=512 dir={args.out}")


if __name__ == "__main__":
    main()
