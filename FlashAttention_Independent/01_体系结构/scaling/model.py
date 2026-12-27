"""固定 16×32、两块在线 BASE2 的控制模型。所有拍号为正沿，首拍接收 start。
无 RTL 轨迹、表格或数值输入。参数决定发射顺序和资源，数据依赖按地址追踪。
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from math import ceil


@dataclass(frozen=True)
class Config:
    name: str
    n: int                  # 物理边长
    rows: int = 0           # 单任务有效行数，0 跟随 n
    columns: int = 0        # 单任务有效列数，0 跟随 n
    supply: int = 8         # 各操作数片内读口，字/拍
    collect: int = 8        # 从对齐寄存队列到结果存储的总写宽度，字/拍
    fifo_write: int = 0     # 0 表示直接全宽并入寄存 FIFO，否则串行写满才可读
    fifo: int = 25          # 整行预留，含飞行中的行，使用沿前计数
    slots: int = 16         # 两个独立部分积库，各多少 8 字槽
    lanes: int = 4          # 合并及饱和直除，单行内每拍并行字数
    stream: bool = True     # QK 逐拍可用，否则等齐 8×32 矩阵块
    stripe_v: bool = True   # V1 优先装入当列片
    ordered: bool = True    # 否则仅用于比对早期分块写
    pair: bool = True
    early_p: bool = False   # 消融，稠密 PV0 可不等待同组 PV1 权重
    hold: tuple = ()        # 局部禁用 take 的拍区间，SRAM 继续服务

    @property
    def m(self):
        return self.rows or self.n

    @property
    def w(self):
        return self.columns or self.n


@dataclass(frozen=True)
class Tile:
    op: str
    r: int
    c: int
    k: int                  # QK 第一键所在块或 PV 起始内积块，都是 0/1
    m: int
    w: int

    @property
    def length(self):
        return 32 if self.op == 'QK' else 8

    @property
    def tag(self):
        # 与 8×8 一致，其他尺寸看 job 索引和 tiles.csv（5 位不足）
        return (16 if self.op == 'PV' else 0) + 8*(self.r//8) + 4*self.k + (self.c//8 if self.op == 'PV' else 0)

    def inputs(self, b):
        if self.op == 'QK':
            return ([32*i + b for i in range(self.r, self.r+self.m)],
                    [512 + 32*j + b for j in range(self.c, self.c+self.w)])
        # P 的虚拟字地址 2048…2303
        return ([2048 + 16*i + 8*self.k + b for i in range(self.r, self.r+self.m)],
                [1024 + 32*(8*self.k + b) + j for j in range(self.c, self.c+self.w)])


def plan(c):
    m, w = c.m, c.w
    assert c.n in (4, 8, 16) and m in (4, 8, 16) and w in (4, 8, 16)
    assert m <= c.n and w <= c.n and c.lanes in (1, 2, 4, 8)
    assert c.supply in (4, 8, 16) and c.collect in (4, 8, 16)
    # 4×4 将 4 个分数子块拼成原 8×8；16×16 一块覆盖四个逻辑块。
    qk = [Tile('QK', r, a, a//8, m, w)
          for g in range(0, 16, max(m, 8))
          for k in range(0, 16, max(w, 8))
          for r in range(g, g+max(m, 8), m)
          for a in range(k, k+max(w, 8), w)]
    pv = [Tile('PV', r, a, k, m, w)
          for g in range(0, 16, max(m, 8))
          for j in range(0, 32, max(w, 8))
          for r in range(g, g+max(m, 8), m)
          for k in range(2)
          for a in range(j, j+max(w, 8), w)]
    if not c.pair:
        pv.sort(key=lambda x: (x.r//8, x.k))
    # 不依赖返回时间，在发射前即可确定每一行的 8 字片编号与槽地址。
    zorder = list(dict.fromkeys(4*i + j//8 for x in pv if x.k == 0
                                for i in range(x.r, x.r+m)
                                for j in range(x.c, x.c+w, min(8, w))))
    assert sorted(zorder) == list(range(64))
    return qk+pv, zorder


def reads(stripe):
    """发出读请求的拍号 -> 外部 8 个地址。仅默认基址，用于比较读顺序。"""
    a = [tuple(base+32*i+j for i in range(8))
         for base in (0, 512, 768, 256) for j in range(32)]
    v = [(r,j) for r in range(16) for j in range(4)]
    if stripe:
        v[32:] = sorted(v[32:], key=lambda x:x[1])
    a.extend(tuple(range(1024+32*r+8*j, 1032+32*r+8*j)) for r,j in v)
    assert sorted(x for beat in a for x in beat) == list(range(1536))
    return dict(enumerate(a, 2))


def ranges(a):
    return ' '.join(str(i) for i in a)


class Blocked(Exception):
    """无进展时保留失败前缀。不给超时填入性能表。"""
    def __init__(self, reason, trace):
        self.trace = trace
        super().__init__(reason)


def simulate(c):
    jobs, zorder = plan(c)
    m, w = c.m, c.w
    ix = {z: i for i,z in enumerate(zorder)}
    rd = reads(c.stripe_v)
    ready = {x:t+2 for t,vec in rd.items() for x in vec}
    last_use, all_uses = {}, Counter()
    # 每个逻辑字首次可读时刻，最后一次从本地存储取出后释放。
    mac = Counter()
    fifo, arrive, shadow = deque(), {}, deque()
    memory = [{}, {}]  # 槽号 -> (owner z, mask), 有效部分积归属
    # 分数队列、从当前工作块取满 8 行后的单个 Softmax 任务
    have = defaultdict(set)
    smblock, idx, next_capture = 0, 0, 1
    smgo, sv, dif = {}, {}, {}
    uid, b, frag, reserved = 0, 0, 0, 0
    last_finish = None
    pend = set()
    active, returned = True, 0
    head, part, retired = 0, 0, 0
    merge, result, out = {}, {}, set()
    trace, stamps, last_activity = [], [], 0
    for t in range(1, 10001):
        # direct4 的 reads/returned 属于内核，末笔内核结果交付后一个沿清零。
        event = dict(cycle=t,returned=returned,fire=0,launch=0,finish=0,tag=-1,beat=-1,
                     push=0,push_tag=-1,push_row=-1,pop=0,pop_tag=-1,pop_row=-1,
                     capture=0,smgo=int(t in smgo),sm_tile=smgo.get(t,-1),
                     exp=dif.get(t,''),sv=int(t in sv),sv_tile=-1,sv_row=-1,
                     take=0,h=-1,part=-1,u=int(t in merge),wr=int(t in result),
                     incoming=result.get(t,-1),retire=0,z=-1,bypass=0,done=0,
                     bus='',mac=mac[t],reserved_pre=reserved,filled_pre=len(fifo),
                     next_job=uid,next_beat=b,store_lhs='',store_rhs='',job=-1,
                     push_job=-1,pop_job=-1,drain_words=0,drain_col=-1,
                     gather_job=-1,gather_row=-1,fifo_write_words=0,shadow_rows=0,
                     prefetch=0,issue_reason='',return_reason='',norm_reason='',commit_reason='')
        # 先用沿前状态判授权，尤其不可拿本沿释放的 FIFO credit 和配对槽。
        if t in sv:
            g,k,i = sv[t]
            event.update(sv_tile=2*g+k, sv_row=i)
            for j in range(8):
                a = 2048+16*(8*g+i)+8*k+j
                assert a not in ready
                ready[a] = t+1
        if uid == len(jobs):
            why = 'tail'
        elif t == 1:
            why = 'start'
        else:
            x = jobs[uid]
            aa, bb = x.inputs(b)
            groups = range(x.r//8, (x.r+x.m-1)//8+1)
            lhs, rhs = [v[frag*c.supply:(frag+1)*c.supply] for v in (aa,bb)]
            assert 0 < max(len(lhs),len(rhs)) <= c.supply
            # 按当前拍必要输入做门槛，再按开始新 tile 的 credit、单行 gather 约束判定。
            why = ''
            if x.op == 'QK':
                if not c.stream:
                    # 8×8 固定读的历史反事实，只用于验证。
                    assert m == w == 8
                    if t < max(ready[(x.r+7)*32+31], ready[512+(x.c+7)*32+31]):
                        why = 'QK_full'
                if any(ready[a]>t for a in lhs+rhs):
                    why = 'QK_data'
            else:
                pblock = x.k if c.early_p else 1
                if any(ready.get(2048+16*(g*8+7)+8*pblock+7, 10**9)>t for g in groups):
                    why = 'P_block'
                elif x.k == 0 and t < ready[1024+32*7+31]:
                    why = 'V0_full'
                elif x.k == 1 and t < ready[1024+32*15+(x.c+x.w-1 if c.stripe_v else 31)]:
                    why = 'V1_slice'
            if not why and b == 0 and reserved + m > c.fifo:
                why = 'credit'
            if (not why and b == x.length-1 and (frag+1)*c.supply >= max(m,w)
                    and last_finish is not None and t < last_finish + m):
                # 等距延迟线每列每拍仅取一个行结果。两个末拍间隔至少为 m。
                why = 'gather'
            if not why:
                event.update(store_lhs=ranges(lhs), store_rhs=ranges(rhs))
                for a in lhs+rhs:
                    assert ready[a] <= t, (t, x, a)
                    assert last_use.get(a) != t
                    last_use[a] = t
                    all_uses[a] += 1
                    pend.add(a)
                frag += 1
                if frag < ceil(max(m, w)/c.supply):
                    event.update(prefetch=1)
                    why = 'input_parts'
                else:
                    assert sorted(pend) == sorted(aa+bb)
                    pend.clear()
                    event.update(fire=1, launch=int(b==0), finish=int(b==x.length-1),
                                 tag=x.tag, beat=b, job=uid)
                    why = x.op
                    if b == 0:
                        stamps.append(dict(job=uid,op=x.op,r=x.r,c=x.c,k=x.k,rows=m,cols=w,
                                           dot=x.length,launch=t,last=-1,first_push=-1,
                                           last_push=-1,first_pop=-1,last_pop=-1))
                    # 对角线 d 上的 m×w 矩形 PE 在发射后 d+1 个沿提交 MAC。
                    for d in range(m+w-1):
                        mac[t+d+1] += min(d+1, m, w, m+w-1-d)
                    b += 1
                    frag = 0
                    if b == x.length:
                        last_finish = t
                        for i in range(m):
                            a = t + w + 1 + i
                            assert a not in arrive, ('gather collision',a,x,i)
                            arrive[a] = uid,i
                        stamps[uid].update(last=t)
                        uid, b = uid+1, 0
        event['issue_reason'] = why

        # 对齐行入列，取出时只看旧队头。collect 不足时逐片搬走，末片释放行。
        release = None
        if head < len(zorder):
            z = zorder[head]
            slot = head % c.slots
            if c.hold and c.hold[0] <= t <= c.hold[1]:
                event['norm_reason'] = 'hold'
            elif any(bank.get(slot) != (z,255) for bank in memory):
                event['norm_reason'] = 'pair'
            elif ready.get(2048+16*(z//4)+15,10**9)>t:
                event['norm_reason'] = 'denom'
            else:
                event.update(take=1,h=head,part=part)
                merge[t+2] = head
                part += 1
                if part*c.lanes == 8:
                    release = slot
                    result[t+19] = z
                    head += 1
                    part = 0
        if fifo:
            jid, i, off = fifo[0]
            x = jobs[jid]
            r = x.r+i
            nwords = min(c.collect, w-off)
            cols = list(range(x.c+off, x.c+off+nwords))
            stall = False
            if x.op == 'PV':
                nxt = {}
                bank = memory[x.k]
                for j in cols:
                    z = 4*r+j//8
                    slot = ix[z] % c.slots
                    old, mask = nxt.get(slot, bank.get(slot,(z,0)))
                    if old != z:
                        stall = True
                        break
                    assert not mask & (1 << (j%8)), ('duplicate PV', x, i)
                    nxt[slot] = z,mask | (1 << (j%8))
                if not stall:
                    assert release not in nxt
                    bank.update(nxt)
            else:
                for j in cols:
                    key = (r//8, j//8, r%8)
                    assert j not in have[key]
                    have[key].add(j)
            if stall:
                event['return_reason'] = 'busy_bank'
            else:
                event.update(drain_words=nwords, drain_col=off, pop_job=jid)
                fifo.popleft()
                if off+nwords < w:
                    fifo.appendleft((jid,i,off+nwords))
                    event['return_reason'] = 'return_parts'
                else:
                    event.update(pop=1,pop_tag=x.tag,pop_row=i)
                    if i == 0:
                        stamps[jid]['first_pop'] = t
                    stamps[jid]['last_pop'] = t
        if release is not None:
            for bank in memory:
                del bank[release]
        if t in arrive:
            jid, i = arrive[t]
            event.update(gather_job=jid,gather_row=i)
            shadow.append((jid,i,0))
        if shadow:
            # 用整行寄存器锁存阵列行，首片可直通；FIFO 各 8 字库独立写使能。
            jid,i,off = shadow.popleft()
            chunk = min(c.fifo_write or w,w-off)
            event['fifo_write_words'] = chunk
            if off+chunk == w:
                event.update(push=1,push_tag=jobs[jid].tag,push_row=i,push_job=jid)
                fifo.append((jid,i,0))
                if i == 0:
                    stamps[jid]['first_push'] = t
                stamps[jid]['last_push'] = t
            else:
                shadow.appendleft((jid,i,off+chunk))
        event['shadow_rows'] = len(shadow)
        assert len(shadow)<=m
        reserved += event['launch']*m - event['pop']
        assert 0 <= len(fifo)+len(shadow) <= reserved <= c.fifo

        # 未完成的一行可在最后一段直通 capture。其他 8×8 逻辑块先存片内。
        g,k = divmod(smblock,2)
        if smblock<4 and t>=next_capture and len(have.get((g,k,idx), ())) == 8:
            event['capture'] = 1
            idx += 1
            if idx == 8:
                # 三层取大与一次历史峰值更新，下一拍 go。差分寄存 + Exp 四级 + 和。
                go = t+4
                smgo[go] = smblock
                if k:
                    dif[go] = 'alpha'
                for i in range(8):
                    dif[go+1+i] = 'P'
                    sv[go+1+i+6] = (g,k,i)
                next_capture = go+8+6+1
                idx, smblock = 0, smblock+1
        if t in smgo:
            for i in range(8):
                assert len(have[smgo[t]//2, smgo[t]%2, i]) == 8
        if dif.get(t) == 'P':
            # P 的差分读数后，原分数数据不再存活。
            g,k,i = sv[t+6]
            del have[g,k,i]
        # 外口，所有实验先完整读取，再允许一拍写 8 个连续字。
        addr = (-1,)*8
        if t in rd:
            addr = rd[t]
            event['bus'] = 'qkv'[addr[0]//512]
            assert t not in result, 'read and write conflict would need explicit output flow control'
        else:
            if t in result:
                assert result[t] not in out
                out.add(result[t])
            z = retired if c.ordered else result.get(t, -1)
            if z in out:
                out.remove(z)
                addr = tuple(range(1536+8*z,1544+8*z))
                event.update(retire=1,z=z,bypass=int(result.get(t)==z),bus='o')
                retired += 1
            elif out:
                event['commit_reason'] = 'head'
            else:
                event['commit_reason'] = 'empty'
        event.update({f'a{i}':a for i,a in enumerate(addr)})
        event.update(reserved=reserved,filled=len(fifo),bank0=len(memory[0]),bank1=len(memory[1]),
                     live_scores=sum(map(len,have.values())),reorder=len(out),done=int(retired==64))
        trace.append(event)
        returned = returned + int(t-1 in rd) if active else 0
        if result.get(t) == 63:
            active = False
        if retired==64:
            break
        if (event['fire'] or event['push'] or event['drain_words'] or event['take'] or
                event['sv'] or event['bus'] or event['wr'] or event['capture']):
            last_activity = t
        if t-last_activity > 96 and (not c.hold or t>c.hold[1]+96):
            raise Blocked(f'no progress since {last_activity}, job={uid} beat={b}, '
                          f'head={head} Q={list(fifo)[:1]} reserved={reserved}, '
                          f'banks={len(memory[0])}/{len(memory[1])}', trace)
    else:
        raise Blocked('timeout',trace)
    assert len(stamps)==len(jobs) and smblock==4 and not have and not fifo and not shadow and not reserved
    assert not out and all(not bank for bank in memory) and len(result)==64
    assert sum(mac.values())==sum(e['mac'] for e in trace)==16384 and max(mac.values())<=m*w
    assert max(mac) <= t
    for first,last,times in [(0,512,16//w),(512,1024,16//m),(1024,1536,16//m),(2048,2304,32//w)]:
        assert all(all_uses[i]==times for i in range(first,last))
    # 已发存储读至最后一次取出后的生命周期，不含输入分片打包暂存。
    deltas = defaultdict(Counter)
    for a,end in last_use.items():
        kind = 'p' if a >= 2048 else 'qkv'[a//512]
        deltas[ready[a]-1][kind] += 1
        deltas[end][kind] -= 1
    totals = Counter()
    for e in trace:
        totals.update(deltas[e['cycle']])
        for kind in 'qkvp':
            e['live_'+kind] = totals[kind]
        e['live_qkv'] = sum(totals[k] for k in 'qkv')
        e['live_qkvp'] = e['live_qkv'] + totals['p']
    assert all(v==0 for v in totals.values())
    return trace, stamps
