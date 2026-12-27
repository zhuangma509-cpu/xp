"""用原台和 course_watch 冷启动 8 种原源组合，实跑 8 个定向样本。

默认只比对已存 CSV。首次生成及确认更改后用 --write。
在项目目录用 fpga/.venv/bin/python -B 运行。只需标准库和 Icarus。
"""
import argparse
import csv
import gzip
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


DOC = Path(__file__).resolve().parents[1]
ROOT = DOC.parents[1]
BASE = ROOT / 'common/baseline/fa350'
TWO = ROOT / '01_体系结构/softmax/rtl2'
NUM = ROOT / '02_数值计算'
GOLD = NUM / 'numeric/results'
OUT = DOC / 'data/joint_smoke.csv'
DESIGN = {'base2': BASE, 'curve10': NUM / 'exp/results/design',
          'u10': NUM / 'fixed/results/u10/design',
          'curve10_u10': NUM / 'fixed/results/curve10_u10/design'}
WATCH = ROOT / 'common/tools/course_watch.sv'
TOP = [BASE / 'tb/simple_sram_8port.v', BASE / 'tb/tb_flash_attention.v', WATCH]
STAMP = ('COURSE cycles=350 first=210 last=350 read_beats=192 write_beats=64 '
         'read_words=1536 write_words=512 order=strict')
PASS = 'PASS: all 512 output words match golden (350 compute cycles)'


def require(test, detail):
    if not test:
        raise RuntimeError(str(detail))


def tool(name):
    local = ROOT.parent / 'fpga/.local/bin' / name
    if local.is_file():
        return local
    installed = shutil.which(name)
    require(installed, f"找不到 {name}")
    return installed


def run(folder, args):
    res = subprocess.run(args, cwd=folder, text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, timeout=45)
    if res.returncode or re.search(r'(?im)\b(?:fatal|fail|error):', res.stdout):
        raise RuntimeError(f"{args[0]} rc={res.returncode}\n{res.stdout[-1500:]}")
    return res.stdout.splitlines()


def digest(data):
    return sha256(data).hexdigest()


def vectors():
    """公开和压力用各自的整数期望。不等尾用该模式已在原台核过的期望。"""
    sums = {k: h for h, k in (s.split() for s in (GOLD / 'SHA256SUMS').read_text().splitlines())}

    def checked(name):
        raw = (GOLD / name).read_bytes()
        require(digest(raw) == sums[name], name)
        return raw

    pub = gzip.decompress((BASE / 'data/qkv.u16be.gz').read_bytes())
    for kind, ids, raw, meta, key in (
        ('public', [0, 2, 568, 938], pub, BASE / 'data/vectors.csv', 'sha'),
        ('stress', [27, 30, 31], checked('stress.qkv.u16be'), GOLD / 'stress_inputs.csv', 'sha256')
    ):
        rows = list(csv.DictReader(meta.read_text().splitlines()))
        gold = {m: checked(f'{m}.{kind}.u16be') for m in DESIGN}
        for i in ids:
            x = raw[i*3072:(i+1)*3072]
            require(str(i) == rows[i]['id'] and digest(x) == rows[i][key], (kind, i))
            yield f"{kind}_{i}_{rows[i]['name']}", x, {
                m: b[i*1024:(i+1)*1024] for m, b in gold.items()}

    x = None
    gold = {}
    for mode in DESIGN:
        source = NUM / 'audit/unequal' / mode
        frame = b''.join(bytes.fromhex((source / f'{k}.mem').read_text()) for k in 'qkv')
        require(x is None or x == frame, mode)
        x = frame
        gold[mode] = bytes.fromhex((source / 'expected.mem').read_text())
        require(gold[mode] == bytes.fromhex((source / 'rtl_output.mem').read_text()), mode)
    yield 'unequal_433476_68', x, gold


def simulate(temp, samples, mode, lanes):
    design = DESIGN[mode]
    names = (BASE / 'synth.f').read_text().splitlines()
    require(len(names) == len(set(names)) == 9 and 'rtl/opt_sm.v' in names, names)
    require((design / 'synth.f').read_text().splitlines() == names, design)
    paths = [(TWO if lanes == 2 and n == 'rtl/opt_sm.v' else design) / n for n in names]
    changed = {n for n, p in zip(names, paths) if (BASE / n).read_bytes() != p.read_bytes()}
    wanted = set()
    if lanes == 2:
        wanted.add('rtl/opt_sm.v')
    if 'curve10' in mode:
        wanted.add('rtl/opt_exp_lane.v')
    if 'u10' in mode:
        wanted.add('rtl/direct4.sv')
    require(changed == wanted, (changed, wanted))
    # 按 synth.f 九源、SRAM、原台、监视器顺序，对拼接的二进制摘要再做 SHA256。
    src_hash = digest(b''.join(sha256(p.read_bytes()).digest() for p in paths + TOP))
    sim = temp / f'{mode}_{lanes}.vvp'
    run(temp, [tool('iverilog'), '-g2012', '-DFA_EXP_MODE=1', '-s', 'tb_flash_attention',
               '-s', 'course_watch', '-o', sim, *paths, *TOP])
    for case, x, expected in samples:
        y = expected[mode]
        require(len(x) == 3072 and len(y) == 1024, case)
        cwd = temp / f'{mode}_{lanes}_{case}'
        build = cwd / 'build'
        build.mkdir(parents=True)
        for i, name in enumerate(['q', 'k', 'v', 'expected']):
            values = (x+y)[i*1024:(i+1)*1024]
            (build / f'{name}.mem').write_text(''.join(values[j:j+2].hex()+'\n'
                                                       for j in range(0, 1024, 2)))
        lines = run(cwd, [tool('vvp'), '-N', sim])
        require([s for s in lines if s.startswith('COURSE ')] == [STAMP]
                and lines.count(PASS) == 1, (case, lines[-6:]))
        actual = bytes.fromhex((build / 'rtl_output.mem').read_text())
        require(actual == y, (mode, lanes, case))
        fields = dict(t.split('=') for t in STAMP.split()[1:])
        yield dict(mode=mode, lanes=lanes, case=case, **fields, mismatch=0,
                   qkv_sha256=digest(x), expected_sha256=digest(y), actual_sha256=digest(actual),
                   sources_sha256=src_hash)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    samples = list(vectors())
    require(len({digest(x) for _, x, _ in samples}) == 8, '重复输入')
    require(len({digest(b''.join(y[m] for _, _, y in samples)) for m in DESIGN}) == 4,
            '样本不能区分四种算术')
    rows = []
    with TemporaryDirectory(prefix='fa_joint_smoke_') as folder:
        for mode in DESIGN:
            for lanes in (8, 2):
                rows.extend(simulate(Path(folder), samples, mode, lanes))
                print(f'PASS {mode} lanes={lanes} cases={len(samples)}', flush=True)
    require(len(rows) == 64, len(rows))
    text = StringIO()
    writer = csv.DictWriter(text, fieldnames=rows[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    if args.write:
        OUT.write_text(text.getvalue())
    require(OUT.read_bytes() == text.getvalue().encode(), '结果与存档 CSV 不符')
    print(f'PASS {len(rows)} cold starts, {512*len(rows)} words, {OUT.name} {digest(OUT.read_bytes())}')


if __name__ == '__main__':
    main()
