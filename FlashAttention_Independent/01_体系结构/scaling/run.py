"""复跑思考题 2，拒绝覆盖输出。先独立预测，再载入参考和实测表格。"""
import argparse
from collections import Counter
import csv
from dataclasses import asdict,replace
from hashlib import sha256
from itertools import product
from math import ceil,log2
import os
from pathlib import Path
import platform
import tempfile
from model import Blocked, Config, simulate
from numeric import review,calibrate,np,replay_sample

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FA = HERE.parents[1]
BASE = FA/'common/baseline/fa350'
HIST = ROOT/'work/nz/fa_verify'


def write(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def read(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def summarize(c,tr,tiles):
    def dates(cond):
        return [e['cycle'] for e in tr if cond(e)]
    issue=dates(lambda e:e['fire'])
    qk=dates(lambda e:e['issue_reason']=='QK')
    pv=dates(lambda e:e['issue_reason']=='PV')
    wr=dates(lambda e:e['wr'])
    writes=dates(lambda e:e['retire'])
    mac=dates(lambda e:e['mac'])
    sm=dates(lambda e:e['sv'])
    merges=dates(lambda e:e['take'])
    returning=dates(lambda e:e['pop'] and e['pop_tag']>=16)
    bus=dates(lambda e:e['bus'])
    overlap=len(set(issue)&set(bus))
    cts=Counter(e['issue_reason'] for e in tr)
    blocks=Counter(e['issue_reason'] for e in tr if issue[0]<e['cycle']<issue[-1] and not e['fire'])
    total=len(tr)
    cold=issue[0]-1
    tail=total-issue[-1]
    useful=sum(e['mac'] for e in tr)
    assert cold+tail+len(issue)+sum(blocks.values())==total
    assert len(writes)==len(wr)==64 and len(bus)==256
    assert len(qk)*c.w*c.m==len(pv)*c.w*c.m==8192
    if c.ordered:
        assert [e['a0'] for e in tr if e['retire']]==list(range(1536,2048,8))
    final=max(e['cycle']+63-e['incoming'] for e in tr if e['wr'])
    assert not c.ordered or final==total
    witness=[e['incoming'] for e in tr if e['wr'] and e['cycle']+63-e['incoming']==final]
    res=dict(name=c.name,n=c.n,m=c.m,w=c.w,supply=c.supply,collect=c.collect,fifo_write=min(c.w,c.fifo_write or c.w),fifo=c.fifo,
             slots=c.slots,lanes=c.lanes,early_p=int(c.early_p),ordered=int(c.ordered),
             total=total,cold=cold,qk=len(qk),pv=len(pv),gaps=sum(blocks.values()),tail=tail,
             first_issue=issue[0],last_qk=qk[-1],first_pv=pv[0],last_issue=issue[-1],
             first_mac=mac[0],last_mac=mac[-1],first_sv=sm[0],last_sv=sm[-1],
             first_pv_row=returning[0],last_pv_row=returning[-1],
             first_take=merges[0],last_take=merges[-1],first_internal=wr[0],last_internal=wr[-1],
             first_write=writes[0],last_write=writes[-1],ordered_bound=final,critical_z=' '.join(map(str,witness)),
             issue_bus=overlap,only_issue=len(issue)-overlap,only_bus=len(bus)-overlap,
             neither=total-len(issue)-len(bus)+overlap,reads=192,writes=len(writes),
             word_lanes=8*len(bus),bytes=16*len(bus),bus_pct=100*len(bus)/total,
             mac=useful,pe_pct=100*useful/(c.n*c.n*total),
             issue_window_pct=100*useful/(c.n*c.n*(issue[-1]-issue[0]+1)),
             active_mac_cycles=len(mac),peak_mac=max(e['mac'] for e in tr),
             cold_to_readback=total+256,II=total,frames_per_Mcycle=1e6/total,
             host_frames_per_Mcycle=1e6/(total+256),f_required_ratio_350=total/350,
             slots_blocked=sum(e['return_reason']=='busy_bank' for e in tr),
             reordered=sum(e['wr']-e['bypass'] for e in tr),
             bypass=sum(e['bypass'] for e in tr),
             norm_pause=sum(e['norm_reason']=='hold' for e in tr),
             order_cost=total-wr[-1],qk_jobs=sum(b['op']=='QK' for b in tiles),
             pv_jobs=sum(b['op']=='PV' for b in tiles))
    for r in ['QK_data','QK_full','V0_full','V1_slice','P_block','input_parts','credit','gather']:
        res['gap_'+r]=blocks[r]
        res['all_'+r]=cts[r]
    for key in ['live_q','live_k','live_v','live_p','live_qkv','live_qkvp','live_scores','bank0','bank1',
                'filled','reserved','reorder','drain_words','fifo_write_words','shadow_rows']:
        res['peak_'+key]=max(e[key] for e in tr)
    return res


def resources(c,tr,tiles):
    # 给出可构造的逻辑位数。FIFO 标签按 job ID + local row，8×8 也可用原 5+3 位。
    n=c.n
    qkv=3*16*32*16
    p=256*16
    score=(64 if c.m<=8 and c.w<=8 else 256)*37
    assert max(e['live_scores'] for e in tr)*37<=score
    partial=2*c.slots*8*37
    fifo=c.fifo*(37*n+ceil(log2(len(tiles)))+ceil(log2(c.m)))
    retire=(64*128+64) if c.ordered else 0
    shadow=c.m*c.w*37 if 0<c.fifo_write<c.w else 0
    # 若按阵列边长保留全部 PE 和全宽出口，即使分条执行也不减。
    dsps=n*n+2*c.lanes+1
    return dict(name=c.name,pe=n*n,active=c.m*c.w,scalar_dsp_proxy=2*c.lanes+1,
                dsp_proxy=dsps,dsp_above_90=max(0,dsps-90),QKV=qkv,P=p,score=score,
                PV=partial,FIFO=fifo,retirement=retire,shadow=shadow,
                subtotal=qkv+p+score+partial+fifo+retire+shadow,
                skew_shift=3*n*(n-1)*16,alignment=37*n*(n-1)//2,prod_acc=69*n*n,
                assemble_holding_max=16*(c.w+c.m) if c.supply<max(c.w,c.m) else 0,
                QK_words=2*8192//c.m if c.w==c.m else 8192//c.w+8192//c.m,
                PV_words=8192//c.w+8192//c.m,
                fifo_row_data_bits=37*n,score_or_partial_write_bits=37*min(c.w,c.collect),
                input_operand_bits=16*min(max(c.m,c.w),c.supply),
                read_A=sum(len(e['store_lhs'].split()) for e in tr),
                read_B=sum(len(e['store_rhs'].split()) for e in tr),
                retire_slots=64 if c.ordered else 0)


def variants():
    a,b,c=Config('a4',4),Config('a8',8),Config('a16',16,slots=32)
    wide=replace(c,name='wide',supply=16,collect=16)
    strip=replace(wide,name='strip',rows=8)
    details=[a,b,c,replace(c,name='strict',fifo_write=8),wide,
             replace(wide,name='gather',fifo=49),
             replace(strip,name='strip_fixed',supply=8,collect=8),strip,
             replace(strip,name='strip8',lanes=8),replace(strip,name='strip8early',lanes=8,early_p=True),
             replace(strip,name='strip8deep',lanes=8,early_p=True,fifo=49),
             replace(b,name='blocked',hold=(200,232)),replace(b,name='fold8',slots=32)]
    tests=[replace(c,name='dead16',slots=16),replace(c,name='short16',fifo=200//16),
           replace(b,name='dead8',slots=4,ordered=False,stream=False,stripe_v=False),
           replace(b,name='unpaired',pair=False,ordered=False,stream=False,stripe_v=False)]
    sweep=[]
    for main in (a,b,c):
        for x,y in product((4,8,16),repeat=2):
            sweep.append(replace(main,name=f'p{main.n}_{x}_{y}',supply=x,collect=y))
        for l in (1,2,4,8):
            sweep.append(replace(main,name=f'l{main.n}_{l}',lanes=l))
        sweep.append(replace(main,name=f'slot32_{main.n}',slots=32))
    for m,w,L,D,E in product((8,16),(8,16),(4,8),(25,49),(False,True)):
        sweep.append(replace(wide,name=f't{m}_{w}_{L}_{D}_{int(E)}',rows=m,columns=w,
                             lanes=L,fifo=D,early_p=E))
    return details,sweep,tests


def history(out):
    """不使用历史周期驱动模型。另测固定读、分块输出和容量扰动。"""
    path=HIST/'ablation/results/sample.csv'
    ans=[]
    cols=dict(cycles='total',first_o='first_write',mac='mac',qk='qk',pv='pv',both='issue_bus',
              first_tx='first_issue',last_tx='last_issue',stall_in='gap_credit',stall_out='slots_blocked',
              peak_a='peak_bank0',peak_b='peak_bank1',peak_f='peak_filled',peak_r='peak_reserved')
    for row in read(path):
        if row['mode']!='base2':
            continue
        key,batch=row['config'],row['batch']
        if batch=='iv' and (key.startswith('fifo') or key.startswith('lanes') or key.startswith('bank')):
            stream=stripe=False
        elif batch=='str_full' and key in ('q','v','qv'):
            stream,stripe='q' in key,'v' in key
        elif batch=='main' and key=='earlyoff':
            stream=stripe=False
        else:
            continue
        cfg=Config(key,8,ordered=False,pair=bool(int(row['pair'])),stream=stream,stripe_v=stripe,
                   fifo=int(row['fifo']),slots=int(row['slots']),lanes=int(row['lanes']))
        s=summarize(cfg,*simulate(cfg))
        diffs=[k for k,v in cols.items() if int(row[k])!=s[v]]
        ans.append(dict(batch=batch,config=key,frames=row['frames'],pred=s['total'],obs=row['cycles'],
                        columns=len(cols),different=' '.join(diffs),**{k:s[v] for k,v in cols.items()}))
    write(out/'history.csv',ans)
    assert not any(r['different'] for r in ans), [r for r in ans if r['different']]
    return len(ans),len(cols)


def plot(out,rows):
    with tempfile.TemporaryDirectory() as cache:
        os.environ['MPLCONFIGDIR']=cache
        import matplotlib as mpl
        mpl.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.font_manager import FontProperties
        face='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
        font=FontProperties(fname=face)
        fig,ax=plt.subplots(figsize=(12.2,5.4),layout='constrained')
        fig.patch.set_facecolor('white')
        labels=[('a4','4×4'),('a8','8×8'),('strict','16×16  同宽存储'),('wide','16×16  扩口'),
                ('strip','8×16  分条'),('strip8deep','8×16  提前 P0、8 路直除、深队列')]
        c=['#a7b6c6','#146b86','#42aa97','#e8ad50','#ab6377']
        for i,(key,label) in enumerate(labels):
            item=rows[key]
            left=0
            for j,col in enumerate(['cold','qk','pv','gaps','tail']):
                value=item[col]
                ax.barh(i,value,left=left,height=.62,color=c[j],
                        label=['首发前','QK 发射','PV 发射','发射间等待','末发后'][j] if not i else None)
                if value>=32:
                    ax.text(left+value/2,i,str(value),ha='center',va='center',
                            fontsize=9 if value<50 else 10,color='white' if j in (1,4) else '#10273a')
                left+=value
            ax.text(left+12,i,f"{left}    {item['pe_pct']:.2f}%",va='center',color='#10273a',fontsize=11,weight='bold')
        ax.set_yticks(range(len(labels)),[v[1] for v in labels],fontproperties=font,fontsize=11)
        ax.invert_yaxis()
        ax.set_xlabel('计算期（拍）   ·   柱末为总拍数及物理阵列有效利用率',fontproperties=font,fontsize=11)
        ax.set_xlim(0,1310)
        ax.set_axisbelow(True)
        ax.grid(axis='x',alpha=.2)
        ax.grid(axis='y',visible=False)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0,pad=8)
        ax.legend(loc='lower right',ncol=2,prop=font,frameon=False)
        ax.set_title('阵列规模与整帧成本   |   外口固定 8×16 位，分条按 256 个 PE 计',loc='left',
                     fontproperties=font,fontsize=15,pad=18)
        fig.savefig(out/'cycles.png',dpi=175)
        plt.close(fig)
        return mpl.__version__


def main(out,rtlf):
    out.mkdir(parents=True,exist_ok=False)
    if not __debug__:
        raise RuntimeError('请用 python3 -B，禁用 -O')
    details,sweep,tests=variants()
    summary,resource,negatives=[],[],[]
    def log(message):
        with (out/'run.log').open('a') as f:
            print(message,file=f)
        print(message,flush=True)
    log(f'python={platform.python_version()} numpy={np.__version__} debug={__debug__} BASE2-public=0..1199')
    log('python3 -B 01_体系结构/scaling/run.py --out NEW_DIRECTORY [--rtl 01_体系结构/trace/evidence/beats.csv]')
    allcfg=details+sweep+tests
    assert len({c.name for c in allcfg})==len(allcfg)
    write(out/'config.csv',[asdict(c) for c in allcfg])
    for c in details+sweep:
        tr,tiles=simulate(c)
        summary.append(summarize(c,tr,tiles))
        resource.append(resources(c,tr,tiles))
        if c in details:
            write(out/c.name/'beats.csv',tr)
            write(out/c.name/'tiles.csv',tiles)
            if c.name=='a8':
                pred=tr
            r=summary[-1]
            log(f"{c.name} = {r['cold']} + {r['qk']} + {r['pv']} + {r['gaps']} + {r['tail']} = {r['total']}")
    for c in tests:
        try:
            simulate(c)
        except Blocked as err:
            write(out/c.name/'prefix.csv',err.trace)
            negatives.append(dict(name=c.name,reason=str(err),valid_cycles=''))
            log(c.name+' expected BLOCKED '+str(err))
        else:
            raise AssertionError('负例意外通过 '+c.name)
    write(out/'summary.csv',summary)
    write(out/'resources.csv',resource)
    write(out/'failures.csv',negatives)
    assert len(pred)==350 and summary[1]['issue_bus']==192
    checks,stats,diffs,sample=review(details+sweep)
    payloads=[]
    for c in details:
        tr,tiles=simulate(c)
        payloads.append(replay_sample(c,tr,tiles,sample))
    write(out/'sample_payload.csv',payloads)
    write(out/'numerical.csv',stats)
    write(out/'arithmetic.csv',checks)
    write(out/'changed_blocks.csv',diffs)
    log(f'PASS integer shapes={len(checks)}, 1200 frames each, 614400 words each, 0 mismatches to BASE2')
    observed,issues=calibrate(details[1],pred,read(rtlf),sample)
    write(out/'calibration.csv',observed)
    if issues:
        write(out/'mismatch.csv',issues)
        raise AssertionError(issues[:3])
    log(f"PASS RTL cycles={len(pred)} fields={len(observed)} checks={sum(r['compared'] for r in observed)}")
    count,cols=history(out)
    log(f'PASS historical BASE2 configurations={count}, fields={cols} per configuration')
    mpl=plot(out,{r['name']:r for r in summary})
    log(f'matplotlib={mpl} controls={len(summary)}, expected blocks={len(negatives)}')
    sources=[HERE/f for f in ('run.py','model.py','numeric.py')]+[
        rtlf,FA/'common/golden/reference.py',BASE/'integer.py',BASE/'SHA256SUMS',BASE/'synth.f',
        BASE/'data/qkv.u16be.gz',BASE/'data/vectors.csv',HIST/'ablation/results/sample.csv',
        HIST/'ablation/results/negative.csv',HIST/'physical/sync350/reopen/route_util_hier.rpt',
        HIST/'physical/sync350/reopen/route_util.rpt',ROOT/'大作业-FA模块.pdf',ROOT/'大作业材料整合/FlashAttention大作业指南.pdf']
    sources += [BASE/f for f in (BASE/'synth.f').read_text().splitlines()]
    sources += [ROOT/'大作业材料整合/code'/p for p in
                ['rtl/flash_attention_top.v','rtl/simple_sram_8port.v','tb/tb_flash_attention.v',
                 'build/q.mem','build/k.mem','build/v.mem']]
    with (out/'inputs.sha256').open('x') as f:
        for path in sources:
            print(digest(path),os.path.relpath(path,ROOT),sep='  ',file=f)
    log('PASS schedule, numerical checks and calibration')
    files=sorted(f for f in out.rglob('*') if f.is_file())
    with (out/'outputs.sha256').open('x') as f:
        for path in files:
            print(digest(path),path.relative_to(out),sep='  ',file=f)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',required=True,type=Path)
    ap.add_argument('--rtl',type=Path,default=HERE.parent/'trace/evidence/beats.csv')
    args=ap.parse_args()
    main(args.out,args.rtl)
