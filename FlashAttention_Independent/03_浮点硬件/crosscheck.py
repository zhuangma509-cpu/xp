"""Read archived RTL, follow the observed scores through a software BASE2 tail."""
import argparse
import csv
from fractions import Fraction
import gzip
from hashlib import sha256
from pathlib import Path
import sys
import tarfile

import numpy as np

HERE = Path(__file__).resolve().parent
SW = HERE / "model/evidence"
RTL = HERE / "verify"
sys.path.insert(0, str(HERE.parent / "common/golden"))
import reference


def rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def actual_scores(x):
    # Replay the scalar quantizer's observed code for each of the Q/K/V words.
    # The first continuous run supplies n=0..65535 in this order, then pressure.
    with gzip.open(RTL / "units/quant_actual.mem.gz", "rt") as f:
        lut = np.empty(65536, dtype=np.uint8)
        for n in range(65536):
            step, packed = next(f).split()
            assert int(step) == n+2 and int(packed, 16) >> 53 == 1
            lut[n] = int(packed, 16) & 255
    codes = lut[x]
    assert codes.tobytes() == (SW / "qkv.u8").read_bytes()
    # Read the independent rational codebook, retain only reachable UQ8.8 points.
    reachable = set(lut.tolist())
    decode = {int(r["hex"], 16): Fraction(r["E4M3"])*256
              for r in rows(HERE / "spec/evidence/codes.csv") if int(r["hex"], 16) in reachable}
    assert len(decode) == 113 and all(v.denominator == 1 for v in decode.values())
    values = np.array([int(decode.get(i, -1)) for i in range(256)], np.int64)[codes]
    assert values.min() == 0 and values.max() == 65536
    software = values[:, 0] @ values[:, 1].transpose(0,2,1)
    # Physical lane zero is at the low end of the 304-bit payload. Merge tiles
    # ordered by frame, Q group, K group and row within the Q group.
    packed_rows = []
    for start in range(0,1200,100):
        with gzip.open(RTL / "array" / f"public_{start:04d}_actual.mem.gz", "rt") as f:
            for line in f:
                p = int(line.split()[1], 16)
                assert p >> 315 == 1 and (p >> 304) & 7 == len(packed_rows) % 8
                packed_rows.append([(p >> n) % (1 << 38) for n in range(0,304,38)])
    observed = np.array(packed_rows, np.int64).reshape(1200,2,2,8,8)
    observed = observed.transpose(0,1,3,2,4).reshape(1200,16,16)
    with gzip.open(RTL / "public/actual.u64le.gz", "rb") as stream:
        scalar = np.frombuffer(stream.read(), dtype="<i8").reshape(1200,16,16,32)[...,-1]
    assert np.all((scalar >> 50) & 1) and np.array_equal(scalar % (1 << 42), observed*4)
    assert np.array_equal(software, observed)
    raw = (observed*4).astype(">i8").tobytes()
    assert raw == (SW / "qk_q18.i64be").read_bytes()
    print("PASS quantizer lookup", codes.size, "scalar & array scores", observed.size,
          "SHA256(Q18)", sha256(raw).hexdigest())
    return observed, values[:, 2]


def rne(a, b):
    q, r = np.divmod(a,b)
    return q + ((r*2 > b) | ((r*2 == b) & (q % 2 == 1)))


def backend(score, v, wrap_u=False):
    """Integer RNE per step. Compute the ROM from exp2, no DUT tables."""
    def weight(delta):
        t = rne(94548 * np.minimum(delta, 1 << 20), 1 << 24)
        k, index = np.divmod(t, 256)
        mant = np.rint(32768 * np.exp2(-index / 256)).astype(np.int64)
        return np.where(delta < (1 << 20), rne(mant, 1 << k), 0)
    left, right = np.hsplit(score.transpose(0,2,1), 2)
    old, peak = left.max(1), score.max(2)
    a = weight(peak-old)[...,None]
    p = weight(old[:,None]-left).transpose(0,2,1)
    q = weight(peak[:,None]-right).transpose(0,2,1)
    u = rne((p @ v[:,:8])*a, 32768) + q @ v[:,8:]
    d = rne(p.sum(2, keepdims=True)*a, 16384) + 2*q.sum(2, keepdims=True)
    if wrap_u:
        u %= 1 << 35
    return np.minimum(rne(2*u, d), 65535)


def compare(label, pred, ref):
    error = np.abs(pred - ref)
    pos = tuple(map(int, np.unravel_index(error.argmax(), error.shape)))
    print(label, "changed words", np.count_nonzero(error), "queries", error.any(2).sum(),
          "frames", error.any((1,2)).sum(), "max", error[pos], "at", pos,
          "reference", ref[pos], "test", pred[pos], "sha256_u16be", sha256(pred.astype(">u2").tobytes()).hexdigest())
    return "".join(f"{label},{f},{r},{c},{ref[f,r,c]},{pred[f,r,c]}\n"
                   for f,r,c in np.argwhere(error))


def netlist_archives():
    # Tie each archived XSim transcript to the sources and reopened netlist.
    for name, count in (("fp8_quant",9),("fp8_mul",6),("fp8_dot",51),("fp8_qk",67),("fp8_qk8",32)):
        array = name == "fp8_qk8"
        filename = "array_edges.tar.gz" if array else "edges.tar.gz"
        prefix = "" if array else name + "/"
        with tarfile.open(HERE/"design/evidence"/filename) as sim, \
                tarfile.open(HERE/"physical/evidence"/(name+".tar.gz")) as impl:
            for entry in sim.extractfile("source.sha256").read().decode().splitlines():
                h, path = entry.split()
                assert sha256((HERE/path).read_bytes()).hexdigest() == h
            assert sim.extractfile(prefix+"exports.sha256").read() == impl.extractfile("exports.sha256").read()
            traces = []
            for engine in ("rtl", "gate"):
                log = sim.extractfile(prefix+engine+".log").read().decode()
                assert all(token not in log.lower() for token in ("fatal:", "error:", "failure:"))
                traces.append([s for s in log.splitlines() if s.startswith(("ROW ","EDGE ","PASS_"))])
            assert traces[0] == traces[1] and len(traces[0]) == count + 1
            assert traces[0][-1].startswith("PASS_")
            print("PASS RTL = XSim", name, traces[0][-1])


def main():
    if not __debug__:
        raise SystemExit("Python assertions disabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-delta", type=Path, help="write changed positions to a new CSV.gz")
    args = parser.parse_args()
    x, meta = reference.public()
    original = x[:, 0] @ x[:, 1].transpose(0,2,1)
    scores, decoded_v = actual_scores(x)
    outputs = {}
    for name, s, v in (("fix_base2", original, x[:,2]), ("e4_qk_base2", scores, x[:,2]),
                       ("e4_v_base2", original, decoded_v), ("e4_qkv_base2", scores, decoded_v)):
        y = backend(s, v)
        with np.load(SW / "raw" / (name+".npz")) as data:
            assert np.array_equal(y, data["out"]), name
        outputs[name] = y
        if name == "fix_base2":
            assert all(sha256(frame.astype(">u2").tobytes()).hexdigest() == record["base2"]
                       for frame, record in zip(y,meta))
        print("PASS independent BASE2", name, y.size, "words", "O[497,6,26]", y[497,6,26])
    assert scores[864,1].tolist() == [1 << 37] + [0]*15
    print("Software counterfactuals, relative to the corresponding widened BASE2 result")
    delta = "experiment,frame,row,col,wide,wrapped\n"
    delta += compare("e4_qk_base2_wrap_S37", backend(scores % (1<<37), x[:,2]), outputs["e4_qk_base2"])
    delta += compare("e4_qkv_base2_wrap_U35", backend(scores, decoded_v, True), outputs["e4_qkv_base2"])
    if args.write_delta:
        with args.write_delta.open("xb") as f:
            f.write(gzip.compress(delta.encode(), mtime=0))
    else:
        assert gzip.decompress((HERE/"acceptance/wrap.csv.gz").read_bytes()) == delta.encode()
        print("PASS archived changes", delta.count("\n")-1)
    netlist_archives()


if __name__ == "__main__":
    main()
