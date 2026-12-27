"""Third-party result audit. Reconstruct address products and credits from
the published CSVs without importing the scaling/ or physical/ implementation.
"""
from collections import Counter
import csv, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = ROOT/'scaling/evidence'
P = ROOT/'physical/rtl2'

def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def run(name,m,w,limit,lanes,fdepth,slots):
    beats = rows(S/name/'beats.csv')
    tiles = rows(S/name/'tiles.csv')
    n = len(beats)
    declared = next(d for d in rows(S/'summary.csv') if d['name']==name)
    budget = int(declared['fifo_write'])
    assert (m,w,limit,lanes,fdepth,slots)==tuple(int(declared[k]) for k in ('m','w','supply','lanes','fifo','slots'))
    assert n==int(declared['total'])
    qk,pv = Counter(),Counter()
    ready = {}
    delivered = {}
    xs,ys = [],[]
    mac,arrive = Counter(),{}
    wout = reads = reserves = fifo = posts = 0
    readout = Counter()
    issued = []
    score_end = {}
    captures = []
    next_burst = 0
    next_free = 1
    busy = [set(),set()]
    frags = [Counter(),Counter()]
    taken = Counter()
    composed = {}
    sequence=[]
    for k,a in enumerate(beats,1):
        i=lambda key:int(a[key])
        assert i('cycle')==k and reserves==i('reserved_pre') and fifo==i('filled_pre')
        assert 0<=i('drain_words')<=int(declared['collect']) and i('fifo_write_words')<=budget
        if a['bus'] in ('q','k','v'):
            for j in range(8):
                addr=i(f'a{j}')
                assert 0<=addr<1536 and addr not in ready
                ready[addr] = k+2
            reads+=1
        if i('sv'):
            b,r = i('sv_tile'),i('sv_row')
            for j in range(8):
                ready[2048+16*(8*(b//2)+r)+8*(b%2)+j]=k+1
            score_end[b] = k
        if i('capture'):
            captures.append(k)
            if len(captures)%8==0:
                next_burst=k+4
        if i('smgo'):
            assert k==next_burst and i('sm_tile')==len(captures)//8-1
        if i('sv'):
            assert k==next_burst+7+i('sv_row')
        for key,vec in [('store_lhs',xs),('store_rhs',ys)]:
            x = list(map(int,a[key].split()))
            assert len(x)<=limit
            for addr in x:
                assert addr in ready and ready[addr]<=k,(name,k,addr,ready.get(addr))
            vec.extend(x)
        if i('launch'):
            reserves+=m
            assert reserves<=fdepth
        if i('fire'):
            assert len(xs)==m and len(ys)==w
            tile=tiles[i('job')]
            assert int(tile['dot'])==(32 if tile['op']=='QK' else 8)
            for x,addr_a in enumerate(xs):
                for y,addr_b in enumerate(ys):
                    mac[k+x+y+1]+=1
                    if addr_a<512:
                        row,dim=divmod(addr_a,32)
                        col,j=divmod(addr_b-512,32)
                        assert dim==j and 0<=col<16
                        qk[row,col,dim]+=1
                    else:
                        row,key=divmod(addr_a-2048,16)
                        vk,col=divmod(addr_b-1024,32)
                        assert vk==key and 0<=row<16
                        pv[row,col,key]+=1
            issued.append(k)
            xs.clear(); ys.clear()
        assert i('mac')==mac[k]
        if i('finish'):
            for r in range(m):
                stamp = k+w+1+r
                assert stamp not in arrive
                arrive[stamp]=(i('job'),r)
        if k in arrive:
            assert (i('gather_job'),i('gather_row'))==arrive[k]
        fifo+=i('push')-i('pop')
        reserves-=i('pop')
        assert 0<=fifo==i('filled')<=reserves==i('reserved')
        if i('pop'):
            label=i('pop_job')
            readout[label]+=1
            assert readout[label]<=m
        if i('drain_words'):
            task = tiles[i('pop_job')]
            if task['op']=='PV':
                # Words of each PV result can only be consumed after both groups commit.
                k_id=int(task['k'])
                row_idx=readout[i('pop_job')]-i('pop')
                assert not i('pop') or row_idx==i('pop_row')
                r=int(task['r'])+row_idx
                for j in range(i('drain_words')):
                    c=int(task['c'])+i('drain_col')+j
                    z=4*r+c//8
                    if not k_id and z not in sequence: sequence.append(z)
                    if not frags[k_id][z]:
                        location = sequence.index(z)%slots
                        assert location not in busy[k_id],(k_id,k,location)
                        busy[k_id].add(location)
                    frags[k_id][z]+=1
                    assert frags[k_id][z]<=8
                    if frags[k_id][z]==8: composed[k_id,z]=k
        if i('take'):
            z=sequence[i('h')]
            assert max(composed[b,z] for b in (0,1)) < k
            assert score_end.get((z//32)*2+1,k)<k
            assert taken[z]==i('part')
            taken[z]+=1
            if taken[z]==8//lanes:
                delivered[z]=k+19
                for bank in busy: bank.remove(sequence.index(z)%slots)
        assert all(len(bank)==i(f'bank{j}') for j,bank in enumerate(busy))
        if i('wr'):
            assert delivered[i('incoming')]==k
        if i('retire'):
            assert i('z')==wout and k==max(next_free,delivered[wout])
            assert [i(f'a{j}') for j in range(8)]==list(range(1536+8*wout,1544+8*wout))
            next_free=k+1
            wout+=1
    assert not (reserves or fifo or xs or ys)
    assert sum(qk.values())==sum(pv.values())==8192 and len(qk)==len(pv)==8192
    assert sum(mac.values())==16384 and max(mac)<=n and max(mac.values())<=m*w and len(delivered)==wout==64
    assert wout==64 and reads==192 and next_free==n+1
    assert len(captures)==32 and all(score_end[b]==captures[b*8+7]+18 for b in range(4))
    gaps=Counter(r['issue_reason'] for r in beats[issued[0]-1:issued[-1]] if r['fire']=='0')
    assert len(issued)+sum(gaps.values())==issued[-1]-issued[0]+1
    resource = next(x for x in rows(S/'resources.csv') if x['name']==name)
    assert int(resource['subtotal'])==sum(int(resource[f]) for f in ('QKV','P','score','PV','FIFO','retirement','shadow'))
    print(name,'qk',len(qk),'pv',len(pv),'max_live_mac',max(mac.values()),'issues',len(issued),
          'gaps',dict(gaps),'body',n,'retire',wout,'first/last',issued[0],issued[-1],'peak_fifo',max(int(r['filled']) for r in beats))

def physical():
    assert hashlib.sha256((P/'result.dcp').read_bytes()).hexdigest()==(P/'exports.sha256').read_text().split()[0]
    direct = list(csv.DictReader((P/'direct.tsv').open(),delimiter='\t'))
    active = [r for r in direct if r['net_type']!='GROUND']
    assert len(active)==2048 and len({r['loc'] for r in active})==64
    assert all(r['a_input']==r['b_input']=='DIRECT' for r in active)
    print('DSP',len(active),min(float(r['min_slack']) for r in active),min(float(r['max_slack']) for r in active))
    for root in [P,ROOT.parents[1]/'work/nz/fa_verify/physical/sync350',ROOT.parents[1]/'work/nz/fa_signoff/research/package_test/final1/ooc']:
        line = next(l for l in (root/'reopen/route_util_hier.rpt').read_text().splitlines() if l.startswith('| flash_attention_top '))
        lut,logic,ram,srl,ff,a,b,dsp = [int(k.strip()) for k in line.split('|')[3:-1]]
        assert lut==logic+ram+srl and dsp==73 and a==b==0
        timing = (root/'reopen/route_timing.rpt').read_text().split('WNS(ns)',1)[1].splitlines()[2].split()
        assert float(timing[1])==float(timing[5])==0
        print(root.name,'LUT',lut,'FF',ff,'WNS',timing[0],'WHS',timing[4])

if __name__=='__main__':
    assert __debug__
    for args in [('a4',4,4,8,4,25,16),('a8',8,8,8,4,25,16),('strict',16,16,8,4,25,32),
                 ('strip8deep',8,16,16,8,49,32)]:
        run(*args)
    physical()
    print('PASS')
