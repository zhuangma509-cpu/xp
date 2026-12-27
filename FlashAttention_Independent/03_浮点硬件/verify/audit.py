"""归档审计。复核原始输入、源码摘要、SV 采样和参考规则，无需重跑 RTL。"""
from pathlib import Path
import gzip
import json
import tempfile

from util import HERE, ROOT, sha
from units import Stream, check_raw


def verify(path):
    for row in (path / "SHA256SUMS").read_text().splitlines():
        expected, name = row.split("  ", 1)
        if sha((path/name).read_bytes()) != expected:
            raise ValueError(f"归档发生变化 {path}/{name}")
    for name, expected in json.loads((path/"source_sha256.json").read_text()).items():
        if sha((ROOT/name).read_bytes()) != expected:
            raise ValueError(f"输入或源文件已变化 {name}")
    print("PASS fingerprints", path.name)


if __name__ == "__main__":
    for name in ("units", "public", "array"):
        verify(HERE/name)
    evidence = HERE/"units"
    meta = json.loads((evidence/"summary.json").read_text())["results"]
    with tempfile.TemporaryDirectory(prefix="fp8-audit-") as tmp:
        for mode, row in meta.items():
            st = Stream(mode, row["seed"])
            source = st.generate()
            assert source == gzip.decompress((evidence/f"{mode}_cycles.mem.gz").read_bytes())
            assert dict(st.stats) == row["counts"]
            check_raw(st, gzip.decompress((evidence/f"{mode}_actual.mem.gz").read_bytes()), Path(tmp))
        for name in ("dot_vectors.csv", "qk_vectors.csv", "pv_merge.csv"):
            assert (Path(tmp)/name).read_bytes() == (evidence/name).read_bytes()
    print("PASS reread all unit outputs and re-derived PV examples")
