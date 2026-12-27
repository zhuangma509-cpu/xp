"""Format the checked tables into a per-point index. No edits to any input."""
from pathlib import Path
import json,sys,csv
H=Path(__file__).resolve().parent
def table(p):return list(csv.DictReader(p.open()))
def title(tag):
    core,scope,period=tag.split('_')
    return f"{core} " + {'bare':'裸核','orig':'原壳','overlap':'重叠壳'}[scope]+' '+period.replace('p','.')+' ns'
def fmt(z):return f"{int(z):,}"
def case(path):
    assert path.parent==H
    points=table(path/'points.csv')
    attempts=table(path/'attempts.csv')
    f=json.loads((path/'first_errors.json').read_text())
    s=json.loads((path/'summary.json').read_text())
    data=table(path/'annotations.csv')
    cases={(d['point'],d['mode']):d for d in attempts if d['status']!='ENVIRONMENT_OOM'}
    labels={'slow_max':'慢 MAX','fast_min':'快 MIN','fast_max':'快 MAX','slow_min':'慢 MIN'}
    familiar={'active_address_X':'地址 X','control_X':'控制 X','host_read_not_accepted':'未接受主机读','host_difference':'主机边界差异','boundary_difference':'边界差异'}
    def ref(r):return '../../'+r['location']
    def label(t,m):
        d=cases[t,m];a=d['status']
        if a=='SKIPPED_AFTER_FAILURE':return '按规则停测'
        if a=='SAMPLES_PASS_ONLY':return f'[观测相符]({ref(d)}/result.json)'
        if a!='FAIL':return a
        if t not in f or m not in f[t]:return '无运行样本'
        g=f[t][m]
        if 'cycle' not in g:return f'[失败]({ref(d)}/result.json)'
        loc=f"拍 {g['cycle']}" if '_bare_' in t else f"tick {g['tick']}"
        reason=familiar.get(g['reason'],g['reason'])
        return f"[{loc} {reason} · {g['b_ps']}/{g['e_ps']}]({ref(d)}/samples.txt)"
    md=['# 指定工件的原生功能与时延检查','',
        '每行锁定首轮四线程实现后重开的唯一 DCP。功能栏为 B、E 两相样本的总行数，数字链接到原始结果。时延栏记录首错并链接到原始采样，时间单位为 ps，依次列 B（沿前 2 ns）和 E（沿上）。裸核拍号从受理沿的 1 开始，主机 tick 从测试脚本首个激励的 0 开始。','',
        '|工作点与导出记录|功能样本|慢 MAX|快 MIN|','|---|---:|---|---|']
    for a in points:
        t=a['point'];z=cases[t,'func']
        func=f"[{z['status']} · {fmt(z['boundaries'])}]({ref(z)}/result.json)" if z.get('boundaries') else z['status']
        md.append(f"|[{title(t)}](../../runs/{t}/export.json)|{func}|{label(t,'slow_max')}|{label(t,'fast_min')}|")
    md+=['','## 交叉角与中断','']
    for a in points:
        t=a['point']
        if any(cases[t,m]['status']!='SKIPPED_AFTER_FAILURE' for m in ('fast_max','slow_min')):
            md.append(f"- {title(t)} 另测快 MAX {label(t,'fast_max')}，慢 MIN {label(t,'slow_min')}。")
    md+=[f"- 其余工作点一旦主角失败就不补交叉角，共 {s['skipped']} 个角按预定规则停测。"]
    for a in attempts:
        if a['status']=='ENVIRONMENT_OOM':
            md.append(f"- {title(a['point'])} {labels[a['mode']]} 的[首次展开]({ref(a)}/elaborate.log)触及控制组内存上限，[内核记录](../../recovery/kernel_oom.log)保留。未启动 XSim，不计为具有样本的角。隔离尝试和原始环境失败均列入[尝试表](attempts.csv)。")
    md+=['','## 首错及可观察控制弧','',
        '控制位按顺序紧排。裸核为 busy、done、wr，斜线后为 en 的十六进制。壳为 busy、done、host_ready，主机地址 600 即十六进制 0x600。控制列先写实测，再写期望。读数据只在获准的访问有效。壳在 ready=0 时显示的总线值不等于已返回一个数据字。X 表示未知，十六进制的 x 无法定位半字节内的具体位。','',
        '|工作点与命令|角与仿真日志|控制实测 → 期望|地址实测 → 期望|busy 上升实测 / 对应 C→Q（ps）|','|---|---|---|---|---|']
    for a in points:
        t=a['point']
        for m in labels:
            z=cases[t,m];d=f[t].get(m)
            if not d:continue
            ctrl=d.get('ctrl_actual','?')+' → '+d.get('ctrl_expected','?')
            addr=d.get('addr_hex','?')+' → '+d.get('expected_addr_hex','?')
            busy=d['busy'];v=', '.join(map(str,busy['observed_ps'])) or '无事件'
            exp=busy['expected_ps']
            text=f"{v} / {exp:g}" if exp is not None else f'{v} / 待证'
            md.append(f"|[{title(t)}]({ref(z)}/commands.txt)|[{labels[m]}]({ref(z)}/simulate.log)|{ctrl}|{addr}|{text}|")
    md+=['','## 每点快慢两份原始 SDF 的文本覆盖','',
        '下表按工作点列出每份 SDF 的计数。互连、IOPATH、SETUPHOLD 和寄存器检查项均已逐份核对。慢快计数相同时只列一次，不同时依次列出慢和快。FF 未列表示该寄存器块未单列 PERIOD 和双 WIDTH。末栏的同位置统计只检查该位置上是否另有 FF 具备这三条记录，不能据此推断动态共享或遗漏。每个工作点链接到完整标注核对。','',
        '|工作点|内部互连|IOPATH|SETUPHOLD|FF 总数|FF 未列|未列且同位置其它 FF 也未列|','|---|---:|---:|---:|---:|---:|---:|']
    for a in points:
        t=a['point'];sdf=[k for k in data if k['point']==t]
        if len(sdf)!=2:continue
        def num(key):return ' / '.join(dict.fromkeys(fmt(d[key]) for d in sdf))
        md.append(f"|[{title(t)}](../../runs/{t}/audit/annotations.json)|"+'|'.join(num(k) for k in ['interconnect','iopath','setuphold','FF','ff_clock_unlisted','ff_unlisted_no_site_record'])+'|')
    md+=['','[全角与拒绝项](attempts.csv) · [原始命令索引](commands.csv) · [标注明细](annotations.csv) · [逐相首错与直接弧](first_errors.json) · [工件及模型摘要](points.csv) · [核对计数](summary.json)','']
    (path/'index.md').open('x').write('\n'.join(md))
if __name__=='__main__':case((H/sys.argv[1]).resolve())
