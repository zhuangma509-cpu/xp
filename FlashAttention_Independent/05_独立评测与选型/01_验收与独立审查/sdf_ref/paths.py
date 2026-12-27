"""Verify original-cone pin visibility, fixed interval and signal classes. No SDF edits."""
from audit import *
def single_ev(q):
    if len(q)!=2 or q[0]!=(0,'x') or q[1][0]<=0 or q[1][1] not in ['0','1']:
        return None
    return q[1]
def examine(k,per,limit):
    cone=W/'onset/11500/trace'; pins=j(cone/'pins.json')
    name='post_time_fast.sdf' if k.startswith('fast') else 'post_time.sdf'
    rows_=[q for q in r(cone/name).splitlines() if '(INTERCONNECT ' in q]
    col=2 if k.endswith('max') else 0
    counts=defaultdict(Counter)
    entries=[];coincident=[]
    assert len(rows_)==4320
    for q in rows_:
        name,src,dst,tail=q.replace(chr(92),'').split(maxsplit=3)
        sn,sp=src.rsplit('/',1);dn,dp=dst.rsplit('/',1)
        assert pins[dn]['inputs'][dp]==src,(src,dst)
        kind=pins[dn]['kind']
        label='LUT' if kind.startswith('LUT') else (kind+'_'+dp.split('[')[0] if kind=='CARRY4' else kind)
        if src not in per or dst not in per:
            counts[label]['unprobed']+=1
            continue
        times=re.findall(r'\( *([\d.\-:]+)\)',tail)
        assert len(times)==2 and times[0]==times[1]
        arc=Fraction(times[0].split(':')[col])
        s=single_ev(per[src]);t=single_ev(per[dst])
        if arc<=0:state='nonpositive'
        elif s is None or t is None or s[1]!=t[1]:state='not_isolated'
        elif t[0]-s[0]==0:state='same_ps'
        elif t[0]-s[0]==int(arc):state='matches_truncated'
        else:state='other_delay'
        counts[label][state]+=1
        if s is not None and t is not None and s[1]==t[1] and arc>0:
            item=[k,limit,label,src,dst,float(arc),s[0],t[0],t[0]-s[0],s[1],state]
            entries.append(item)
        if kind=='CARRY4' and dp.split('[')[0] in ('S','DI'):
            coincident.append(per[dst]==per[src] and len(per[src])>1)
    print(k,limit,'ALL CARRY4 DI/S with nonempty identical histories',sum(coincident),'of',len(coincident))
    return dict(counts=counts,vector_equal_nonempty=sum(coincident),vector_total=len(coincident)),entries
report={};allrows=[]
for k in K:
    for t in (10000,495750):
        hist=evstream(W/'onset/11500'/k/'BASE',t)
        rec,tab=examine(k,hist,t)
        report[k+'_'+str(t)]=rec
        allrows.extend(tab)
dump('cone_single',report)
with (B/'edges.csv').open('x') as out:
    csv.writer(out,lineterminator='\n').writerows([['corner','until_ps','class','source','destination','selected_ps','source_ps','destination_ps','measured_ps','to','state'],*allrows])
