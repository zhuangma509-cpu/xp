"""Rebuild one fixed course-interface design from nine registered RTL sources.

The output is a fresh tree with the unchanged manifest order and XDC.
Run after any opt_sm/opt_exp_lane/u10 choices. The base tree is never written.
"""
import argparse
import forward
import reciprocal
import split
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'common/baseline/fa350'
# Number of restoring steps per CE register. The 12-stage control separates
# the original clamp and rounding logic from the paired middle steps.
STEPS = {
    '16': [1]*16, '12': [1]*4 + [2]*4 + [1]*4, '8': [2]*8,
    '7': [1]+[3]*4+[2,1], '6': [2,3,3,3,3,2],
    '5': [2,4,4,4,2], '4': [4]*4,
}

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError(f'Expected exactly one occurrence of {old!r}, got {s.count(old)}')
    return s.replace(old, new)


def divider(original, steps):
    if sum(steps) != 16:
        raise ValueError('Need 16 restoring steps')
    if len(steps) == 16:
        return original
    stops = []
    k = 0
    for count in steps:
        k += count
        stops.append(k-1)
    mask = sum(1 << i for i in stops)
    s = once(original, '// 16 CE advances.', f'// {len(steps)} CE advances.')
    s = once(s, '    genvar i;', f"""    // Bit i is one when iteration i ends in a CE register.
    localparam [15:0] PIPE_END=16'h{mask:04x};
    genvar i;""")
    start, end = s.index('        reg [36:0] nw;'), s.index('    end endgenerate')
    return s[:start] + """        wire [36:0] step_result={bit_ok ? trial[20:0] : work[i][35:15],work[i][14:0],bit_ok};
        if(PIPE_END[i]) begin: sampled
            reg [36:0] nw;
            reg [20:0] nd;
            always @(posedge clk) if(ce) begin
                nw<=step_result;
                nd<=den[i];
            end
            assign work[i+1]=nw;
            assign den[i+1]=nd;
        end else begin: combined
            assign work[i+1]=step_result;
            assign den[i+1]=den[i];
        end
""" + s[end:]


def retime(s, stages):
    if stages == 16:
        return s
    k = stages+1
    s = once(s, '16 stages of exact division', f'{stages} stages of exact division')
    s = once(s, 'reg [17:0] live;', f'reg [{k}:0] live;')
    s = once(s, 'ids[0:17]', f'ids[0:{k}]')
    s = once(s, 'kpipe<=17;', f'kpipe<={k};')
    s = once(s, 'live[16:0]', f'live[{k-1}:0]')
    if s.count('live[17]') != 2 or s.count('ids[17]') != 3:
        raise ValueError('Changed pipe layout')
    return s.replace('live[17]', f'live[{k}]').replace('ids[17]', f'ids[{k}]')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--src', type=Path, default=BASE)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--stages', choices=list(STEPS)+['recip'], default='16')
    p.add_argument('--q-forward', action='store_true')
    p.add_argument('--pv-forward', action='store_true')
    w = p.add_mutually_exclusive_group()
    w.add_argument('--wave-forward', action='store_true')
    w.add_argument('--stream', action='store_true', help="No FIFO, accepts every row, fixed course grants only")
    p.add_argument('--late-clamp', action='store_true')
    p.add_argument('--legacy-lf', action='store_true', help='Match the LF-only first seven trials')
    p.add_argument('--layout', choices=['half','pair','middle'], help='Second group PV uses two local V read ports')
    p.add_argument('--natural', action='store_true', help='Ablate the partial bank read reordering')
    opt = p.parse_args()
    sources = (opt.src/'synth.f').read_text().splitlines()
    if sources != (BASE/'synth.f').read_text().splitlines():
        raise ValueError('Use the frozen nine-source order')
    files = ['synth.f', 'design.xdc'] + sources
    src = {f:(opt.src/f).read_bytes().decode() for f in files}
    if opt.legacy_lf:
        src = {f:data.replace('\r\n','\n') for f,data in src.items()}
    if opt.stages == 'recip':
        if opt.late_clamp:
            p.error('late clamp requires direct division')
        src['rtl/direct4.sv'], src['rtl/div.sv'] = reciprocal.install(src['rtl/direct4.sv'], once)
        src['rtl/direct4.sv'] = retime(src['rtl/direct4.sv'], 4)
    else:
        src['rtl/div.sv'] = divider(src['rtl/div.sv'], STEPS[opt.stages])
        src['rtl/direct4.sv'] = retime(src['rtl/direct4.sv'], int(opt.stages))
    d, a = 'rtl/direct4.sv', 'rtl/wave.sv'
    if opt.q_forward:
        src[d] = forward.q_forward(src[d], once)
    if opt.pv_forward:
        src[d] = forward.pv_forward(src[d], once)
    if opt.wave_forward or opt.stream:
        src[a] = forward.wave_forward(src[a], once, opt.stream)
    if opt.late_clamp:
        if opt.stages == '16':
            p.error('late clamp is for grouped direct division')
        src['rtl/div.sv'] = forward.late_clamp(src['rtl/div.sv'], once)
    if opt.layout:
        src[d], src[a] = split.split_v(src[d], src[a], opt.layout, once, opt.natural)
    opt.out.mkdir(parents=True, exist_ok=False)
    (opt.out/'rtl').mkdir()
    lines = []
    for f, data in src.items():
        (opt.out/f).write_text(data)
        lines.append(sha256(data.encode()).hexdigest()+'  '+f+'\n')
    (opt.out/'arch.sha256').write_text(''.join(lines))
    print(f'{opt.out}  manifest={sha256("".join(lines).encode()).hexdigest()}')


if __name__ == '__main__':
    main()
