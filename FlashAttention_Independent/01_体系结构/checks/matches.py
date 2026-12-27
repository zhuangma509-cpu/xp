"""把完整复跑中新生成的 CSV 和 gzip 内容同原始记录逐字节比对，标准输出为 CSV。"""
import csv
import gzip
from hashlib import sha256
from pathlib import Path
import sys


def payload(p):
    b = p.read_bytes()
    return gzip.decompress(b) if p.suffix == '.gz' else b


if __name__ == '__main__':
    if len(sys.argv) != 2 or not __debug__:
        raise SystemExit('python3 -B checks/matches.py FULL_DIR')
    saved = Path(__file__).resolve().parents[1]
    fresh = Path(sys.argv[1]).resolve(strict=True)
    assert saved != fresh and 'PASS full' in (fresh/'run.log').read_text()
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(['fresh_path', 'saved_path', 'bytes_raw', 'sha256_raw', 'equal'])
    for name in ('trace', 'scaling', 'softmax'):
        src = saved / name
        if name != 'trace':
            src /= 'evidence'
        dst = fresh / name
        def paths(root):
            return {f.relative_to(root) for f in root.rglob('*')
                    if f.suffix in ('.csv', '.gz') and f.is_file()}
        files = paths(dst)
        expected = {p for p in paths(src) if not (name=='trace' and p.parts[0]=='grant_partial')}
        assert files and files == expected, (name, files ^ expected)
        for p in sorted(files):
            a, b = payload(dst/p), payload(src/p)
            writer.writerow([(dst/p).relative_to(fresh), (src/p).relative_to(saved),
                             len(a), sha256(a).hexdigest(), int(a==b)])
            assert a == b, p
