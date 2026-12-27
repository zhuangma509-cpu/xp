"""按模型的物理任务重放数据，用另一套整数算法核对两块在线语义。"""
import hashlib
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'common/golden'))
import reference as ref
from model import plan

ROM = np.rint(np.exp2(-np.arange(256)/256) * 32768).astype(np.int64)


def rne(n,d):
    y, r = np.divmod(n,d)
    up = (2*r > d) | ((2*r == d) & (y%2==1))
    return y + up


def exp_neg(d):
    assert d.min()>=0
    code = rne(np.minimum(d,2**20)*94548,2**24)
    return np.where(d>=2**20,0,rne(ROM[code & 255],1 << (code>>8)))


def arithmetic(x, cfg, block=8):
    """分数与部分积根据任务形状逐块构建。block!=8 只用于改变算法的反例。"""
    q,k,v = ref.codes(x).transpose(1,0,2,3)
    tiling, order = plan(cfg)
    ns = (len(x),16)
    s = np.full(ns+(16,), -1, dtype=np.int64)
    for j in tiling:
        if j.op=='QK':
            rows,cols = slice(j.r,j.r+j.m),slice(j.c,j.c+j.w)
            assert (s[:,rows,cols]==-1).all()
            s[:,rows,cols] = q[:,rows,:] @ k[:,cols,:].transpose(0,2,1)
    assert 0<=s.min()<=s.max()<2**37
    d = np.zeros(ns+(1,),dtype=np.int64)
    u = np.zeros_like(v)
    p = np.zeros_like(s)
    old = None
    parts = []
    for lo in range(0,16,block):
        sl = slice(lo,lo+block)
        peak = s[:,:,:lo+block].max(axis=-1,keepdims=True)
        if old is not None:
            alpha = exp_neg(peak-old)
            u = rne(u*alpha,32768)
            d = rne(d*alpha,32768)
        old = peak
        p[:,:,sl] = exp_neg(peak-s[:,:,sl])
        if block == 8:
            partial = np.full_like(u,-1)
            for j in tiling:
                if j.op=='PV' and j.k*8==lo:
                    r,c = slice(j.r,j.r+j.m),slice(j.c,j.c+j.w)
                    assert (partial[:,r,c]==-1).all()
                    partial[:,r,c] = p[:,r,sl] @ v[:,sl,c]
            assert 0<=partial.min()<=partial.max()<2**34
        else:
            partial = p[:,:,sl] @ v[:,sl,:]
        parts.append(partial)
        d += 2*p[:,:,sl].sum(axis=-1,keepdims=True)
        u += partial
        assert 65536<=d.min()<=d.max()<=2**20 and u.max()<2**35
    y = np.empty_like(v)
    for z in order:
        row,j = divmod(z,4)
        for part in range(0,8,cfg.lanes):
            sl = slice(j*8+part,j*8+part+cfg.lanes)
            y[:,row,sl] = np.minimum(65535,rne(2*u[:,row,sl],d[:,row,:]))
    return y, dict(s=s,p=p,alpha=alpha if block<16 else None,d=d,u=u,parts=parts)


def review(configs):
    x,meta = ref.public()
    real,target = ref.mathematical(x)
    integer = ref.integer(x,'base2')
    for f,t in zip(integer,meta,strict=True):
        assert hashlib.sha256(f.astype('>u2').tobytes()).hexdigest()==t['base2']
    groups = dict(teacher=[0],all=list(range(len(x))),
                  unique=sorted(np.unique([r['sha'] for r in meta],return_index=True)[1]))
    for i,row in enumerate(meta):
        groups.setdefault('suite_'+row['suite'],[]).append(i)
    stats, diffs, model_checks = [], [], []
    # QK/PV 数据通路只与有效行、列及归一化宽度有关，控制停顿无数据依赖。
    shapes = {}
    for c in configs:
        key = c.m,c.w,c.lanes
        if key in shapes:
            continue
        y,state = arithmetic(x,c)
        assert np.array_equal(y,integer), (c.name,'numerical mismatch')
        shapes[key] = c.name
        model_checks.append(dict(first_config=c.name,m=c.m,w=c.w,lanes=c.lanes,
                                 frames=len(x),words=y.size,different=0,
                                 sha256_u16be=hashlib.sha256(y.astype('>u2').tobytes()).hexdigest(),
                                 max_score=state['s'].max(),max_D=state['d'].max(),max_U=state['u'].max()))
    for block in (8,4,16):
        y, state = arithmetic(x,configs[0],block)
        for name, group in groups.items():
            ids = np.array(group)
            delta = y[ids]-integer[ids]
            pos = np.unravel_index(np.abs(delta).argmax(),delta.shape)
            case,r,c = ids[pos[0]],pos[1],pos[2]
            stats.append(dict(keys_per_block=block,group=name,
                              diff_base2=np.count_nonzero(delta),max_vs_base2=np.abs(delta).max(),
                              first_worst_frame=case,row=r,col=c,
                              **ref.metrics(y[ids],real[ids],target[ids],ids)))
            if name=='all' and block!=8:
                diffs.append(dict(keys=block,frame=case,row=r,col=c,
                                  prediction=y[case,r,c],base2=integer[case,r,c],
                                  target=target[case,r,c],real=real[case,r,c],
                                  scores=' '.join(map(str,state['s'][case,r,:])),
                                  weights=' '.join(map(str,state['p'][case,r,:])),
                                  D=state['d'][case,r,0],U=state['u'][case,r,c]))
    return model_checks,stats,diffs,x[0:1]


def pack(vec,width=16):
    return sum(int(v) << (width*i) for i,v in enumerate(vec))


def calibrate(cfg,tr,rtl,sample):
    """Miter on architecturally defined events and data, ignore invalid payloads only."""
    y, st = arithmetic(sample,cfg)
    assert cfg.n==cfg.m==cfg.w==8 and cfg.lanes==4
    assert len(tr) == len(rtl) and len(tr)>0
    p,s,a,d,u = [st[k][0] for k in ('p','s','alpha','d','u')]
    parts = [x[0] for x in st['parts']]
    local = s[:,:8].max(1)
    full = s.max(1)
    data = np.r_[sample.flatten(),y.flatten(),p.flatten()]
    observed, issues = {}, []
    def check(key, val, base=10):
        raw = rt[key]
        try:
            actual = int(raw,base)
        except ValueError:
            actual = raw
        cnt = observed.setdefault(key, [0,0])
        cnt[0]+=1
        if actual!=val:
            cnt[1]+=1
            if cnt[1]<=3:
                issues.append(dict(cycle=t,signal=key,expected=val,observed=actual))
    def vec_from_id(h,part):
        return h//32*8+h%8,slice((h//8%4)*8+4*part,(h//8%4)*8+4*part+4)
    delay = lambda n: tr[t-1-n] if t>n else {}
    for e,rt in zip(tr,rtl,strict=True):
        t = e['cycle']
        for name in ('cycle','launch','fire','finish','push','pop','smgo','sv','take','wr',
                     'retire','bypass','mac',*(f'a{i}' for i in range(8))):
            check(name,e[name])
        for target,source in dict(reserved_after='reserved',filled_after='filled',
                                  first_count_after='bank0',second_count_after='bank1',
                                  valid_count_after='reorder',done_after='done',u_valid='u').items():
            check(target,e[source])
        check('busy_after',1-e['done'])
        check('en',255 if e['bus'] else 0)
        check('write',e['retire'])
        check('returned',e['returned'])
        check('diag',sum(delay(i+1).get('fire',0)<<i for i in range(15)),16)
        check('store',int(e['wr'] and not e['bypass']))
        if e['bus']:
            check('bus',pack(data[e[f'a{i}']] for i in range(8)),16)
        if e['fire']:
            check('fire_tag',e['tag'])
            check('beat',e['beat'])
            for name in ('lhs','rhs'):
                check(name,pack(data[int(v)] for v in e['store_'+name].split()),16)
        for op,port in (('push','aligned'),('pop','result')):
            if not e[op]:
                continue
            i, tag = e[op+'_row'],e[op+'_tag']
            check(op+'_tag',tag)
            check(op+'_row',i)
            r,k,j = (tag>>3&1)*8+i,tag>>2&1,tag&3
            row = parts[k][r,j*8:j*8+8] if tag>>4 else s[r,k*8:k*8+8]
            check(port,pack(row,37),16)
        if e['smgo']:
            check('smtag',e['sm_tile'])
        # exp signals sample the registered diff at the next edge.
        inp = delay(1).get('exp','')
        check('exp',int(bool(inp)))
        check('exp_out',int(bool(delay(5).get('exp',''))))
        if inp:
            check('exp_alpha',int(inp=='alpha'))
            e1 = tr[t-1+(5 if inp=='P' else 6)]
            g,k = divmod(e1['sv_tile'],2)
            check('exp_q',g)
            check('exp_k',k)
            if inp=='P':
                check('exp_row',e1['sv_row'])
                r=8*g+e1['sv_row']
                diff=(full if k else local)[r]-s[r,k*8:k*8+8]
            else:
                diff=(full-local)[g*8:g*8+8]
            check('dif',pack(diff,37),16)
        if delay(5).get('exp'):
            batch = delay(5)['exp']
            e1 = tr[t-1+(1 if batch=='P' else 2)]
            g,k = divmod(e1['sv_tile'],2)
            expected = p[g*8+e1['sv_row'],k*8:k*8+8] if batch=='P' else a[g*8:g*8+8,0]
            check('exp_data',pack(expected),16)
        if e['sv']:
            g,k = divmod(e['sv_tile'],2)
            r = 8*g+e['sv_row']
            for key,value in [('sq',g),('sk',k),('sr',e['sv_row'])]:
                check(key,value)
            check('p',pack(p[r,k*8:k*8+8]),16)
            if k:
                check('dval',d[r,0],16)
                check('alpha',a[r,0],16)
        if e['take']:
            check('head',e['h'])
            check('part',e['part'])
        if e['u']:
            h, part = delay(2)['h'],delay(2)['part']
            r,sl=vec_from_id(h,part)
            check('u_id',8*h+part)
            check('merged',pack(u[r,sl],35),16)
            check('d2',d[r,0],16)
        check('norm_valid',delay(18).get('take',0))
        if delay(18).get('take'):
            r,sl=vec_from_id(delay(18)['h'],delay(18)['part'])
            check('norm',pack(y[0,r,sl]),16)
        if e['wr']:
            check('target',delay(19)['h'])
            check('incoming',e['incoming'])
            z=e['incoming']
            check('wd',pack(y.reshape(64,8)[z]),16)
        if e['retire']:
            check('z',e['z'])
    return [dict(signal=k,compared=n,mismatched=m) for k,(n,m) in observed.items()],issues


def replay_sample(cfg,events,tiles,sample):
    """直接消费事件中的取数地址、各项任务描述和提交目的地址，检查样例装配。"""
    y,st=arithmetic(sample,cfg)
    qkv=sample.ravel()
    p=st['p'][0]
    s=st['s'][0]
    parts=[x[0] for x in st['parts']]
    src, used = {},set()
    lhs,rhs=[],[]
    acc={}
    num=0
    serial=[]
    committed=np.full((16,32),-1,dtype=np.int64)
    for e in events:
        t=e['cycle']
        if e['bus'] in ('q','k','v'):
            for i in range(8):
                addr=e['a'+str(i)]
                assert addr not in src
                src[addr]=(t+2,int(qkv[addr]))
        if e['sv']:
            g,k=divmod(e['sv_tile'],2)
            r=8*g+e['sv_row']
            for j in range(8*k,8*k+8):
                src[2048+16*r+j]=(t+1,int(p[r,j]))
        for key,dest in [('store_lhs',lhs),('store_rhs',rhs)]:
            for a in map(int,e[key].split()):
                dt,v=src[a]
                assert t>=dt
                used.add(a)
                dest.append(v)
        if e['fire']:
            assert len(lhs)==cfg.m and len(rhs)==cfg.w
            mac=np.outer(lhs,rhs)
            lhs.clear()
            rhs.clear()
            num+=mac.size
            key=e['job']
            acc[key]=acc.get(key,0)+mac
        if e['push']:
            key=e['push_job']
            tile=tiles[key]
            row=tile['r']+e['push_row']
            srcmat=s if tile['op']=='QK' else parts[tile['k']]
            expected=srcmat[row,tile['c']:tile['c']+tile['cols']]
            assert np.array_equal(acc[key][e['push_row']],expected),(cfg.name,t,key,row)
        if e['drain_words']:
            # 一次写入全部 8 字片，宽回口同拍相邻两片必须可交错到不同库。
            if e['drain_words']>8:
                assert e['drain_col']==0 and cfg.collect>=16 and cfg.slots%2==0
        if e['retire']:
            for i in range(8):
                a=e['a'+str(i)]-1536
                r,j=divmod(a,32)
                assert committed[r,j]<0
                committed[r,j]=y[0,r,j]
                serial.append(a)
    assert used==set(range(1536)) | set(range(2048,2304))
    assert not lhs and not rhs and num==16384 and np.array_equal(committed,y[0])
    assert serial==list(range(512))
    return dict(name=cfg.name,frame=0,unique_operand_words=len(used),mac=num,
                rows=sum(e['push'] for e in events),words=len(serial),ordered=True,
                sha256_u16be=hashlib.sha256(committed.astype('>u2').tobytes()).hexdigest())
