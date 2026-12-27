"""Recover actual address aliases, X paths and complete boundary state from recorded pin streams."""
from lib_address import *
def history(path,cut=None):
    h=collections.defaultdict(list)
    tm=0
    for l in path.open():
        tag,t,pin,v=l.split(); t=int(t)
        assert t>=tm
        if cut is not None and t>cut:break
        tm=t
        if not h[pin] or h[pin][-1][1]!=v:h[pin].append((t,v))
    return h
def state(v,t):
    return next((x for tm,x in reversed(v) if tm<=t),'x')
def vector(h,prefix,t,n=11,suf=']'+'/Q'):
    return ''.join(state(h[f'{prefix}[{i}{suf}'],t) for i in reversed(range(n)))
def knownx(h):
    return sorted((v[i][0],n,v[i-1][1]) for n,v in h.items() for i in range(1,len(v)) if v[i][1]=='x' and v[i-1][1] in '01')
def driver(p):
    g=graph.Graph(str((native if p==11500 else T/'export307')/'models'))
    return {i:g.pins[f'sram_addr[{i}]'] for i in range(88)}
def analyze(d,p,mode,g,style='BASE',dest=None):
    side,field=mode.split('_')
    tr=d/'trace';pins=read(tr/'pins.json')
    runout=d/mode/style if dest is None else dest
    period_extra=37 if style=='IDLE' else 0;reset_extra=3 if style=='RESET' else 0
    rst=clk(p)+p*(21+reset_extra)+2000
    start=clk(p)+p*(26+period_extra)+2000
    accept=clk(p)+p*(27+period_extra)
    edge=accept+p; b=edge-2000
    h=history(runout/'events.txt',edge)
    assert all(z[0][0]==0 for z in h.values())
    obs=rows(runout/'samples.txt')
    B,E=[z for z in obs if int(z[1]) in (b,edge)]
    assert B[0]=='b' and E[0]=='e' and B[2:]==E[2:] and B[2:8]==['1','0','1','0','0','ff']
    assert B[-1]==vector(h,'top/addr',edge,88,']')
    st={k:v[-1][1] for k,v in h.items()}
    xs=sorted(i for i,ch in enumerate(B[-1][::-1]) if ch=='x')
    roots=collections.defaultdict(list); paths=[]
    def walk(i,path):
        k=path[-1].rsplit('/',1)[0]
        assert k in pins and st[path[-1]]=='x',(i,k,path)
        unknown=[(k+'/'+pin,src) for pin,src in pins[k]['inputs'].items() if st.get(k+'/'+pin)=='x']
        if not unknown:
            roots[k].append(i); paths.append(path)
        for sink,v in unknown:
            assert st.get(v)=='x' and v not in path,(sink,v,st.get(v))
            walk(i,path+[sink,v])
    for i in xs:walk(i,[f'top/addr[{i}]',g[i]])
    kx=knownx(h)
    rdata={}; dsdf=(tr/src_sdf(side)).read_text().replace('\\','')
    for k,I in roots.items():
        bdy=dsdf.split('(INSTANCE '+k+')',1)[1].split('\n(CELL ')[0]
        inp=pins[k]['inputs']; kind=pins[k]['kind']
        assert all(st.get(k+'/'+sig) in ['0','1'] for sig in inp)
        hh={n.split('/')[-1]:v for n,v in sorted(h.items()) if n.startswith(k+'/')}
        times=[v[-1][0] for n,v in hh.items() if n in inp]
        item=dict(kind=kind,addr_bits=sorted(I),inputs_settled_ps=max(times),pin_history=hh,
                  pulse50='(PATHPULSE (50.0))' in bdy)
        if kind=='CARRY4':
            ci=int(st[k+'/CI'])|int(st[k+'/CYINIT'])
            di=vector(h,k+'/DI',edge,4,']');sel=vector(h,k+'/S',edge,4,']');o=vector(h,k+'/O',edge,4,']')
            truth=''
            for dd,ss in zip(di[::-1],sel[::-1]):
                truth=str(int(ss)^ci)+truth;ci=ci if ss=='1' else int(dd)
            item.update(DI=di,S=sel,CI=st[k+'/CI'],O=o,O_truth=truth)
        rdata[k]=item
    control=rows(runout/'control.txt')
    def transitions(col):
        return [(int(z[0]),z[col]) for i,z in enumerate(control) if i==0 or z[col]!=control[i-1][col]]
    assert [t for t,j in transitions(1) if j=='1']==[0] and transitions(1)[-1]==(100000,'0')
    assert transitions(3)[-1]==(rst,'1') and transitions(4)[-2:]==[(start,'1'),(accept+2000,'0')]
    assert next(t for t,j in transitions(2) if j=='1')==clk(p)
    k_top=[v for v in kx if v[1].startswith('top/addr')]
    k_root=[v for v in kx if v[1].rsplit('/',1)[0] in roots]
    at={}
    for t in [0,1000,10000,100000,clk(p),rst,start,accept,accept+1000,b,edge]:
        at[t]=[int(vector(h,key,t),2) if 'x' not in vector(h,key,t) else None for key in ('core/q_reg','core/k_reg','core/v_reg','base_reg')]
    rr=dict(period=p,mode=mode,style=style,gsr=transitions(1),rst=transitions(3),start=transitions(4),first_clock=clk(p),accepted=accept,
            B=B,E=E,unknown_addr_bits=xs,first_known_to_X=kx[:1],first_addr_known_to_X=k_top[:1],root_known_to_X=k_root,
            addr_histories={i:h[f'top/addr[{i}]'] for i in xs},roots=rdata,paths=paths,
            q_k_v_out_at_ps=at,last_addr_transition_ps=max(h[f'top/addr[{i}]'][-1][0] for i in range(88)),
            base_transitions={k:v for k,v in h.items() if re.match(r'^(?:base|core/[qkv])_reg\[\d+\]/Q$',k)})
    if dest is None:
        ref=(fixture/mode if p==11500 else T/'gate307'/(side+'-extra'))/'samples.txt'
        exp=rows(ref)
        if style=='BASE':
            assert all(x[:9]==y[:9] for x,y in zip(obs,exp)) and len(obs)>=len(exp)
            rr.update(matched_full=len(exp))
        else:
            assert B[2:]==read(d/mode/'BASE/prefix.json')['first_read'][2:]
    return rr
def main(top,save):
    fac={}
    save.mkdir();calls=[]
    with (save/'report.csv').open('x') as ff:
        w=csv.writer(ff,lineterminator='\n')
        w.writerow('period_ps mode style rst_ps start_ps accept_ps B_ps E_ps first_known_to_X first_root_known_to_X first_top_known_to_X last_top_transition x_count root_count x_bits roots prefix'.split())
        for base in sorted(top.glob('*/*/BASE/prefix.json')):
            d=base.parents[2]; p=int(d.name)
            if p not in fac:fac[p]=driver(p)
            mode=base.parents[1].name
            for style in ['BASE','RESET','IDLE']:
                if not (d/mode/style/'prefix.json').is_file():continue
                x=analyze(d,p,mode,fac[p],style)
                kind=f'{p}_{mode}_{style}'; write(save/(kind+'.json'),x)
                if style=='BASE': std=x
                else:
                    for k in ['roots','unknown_addr_bits','addr_histories','first_known_to_X','first_addr_known_to_X','root_known_to_X','last_addr_transition_ps']:
                        assert x[k]==std[k],(kind,k)
                first=lambda k: (x[k][0][0] if x[k] else None)
                w.writerow([p,mode,style,x['rst'][-1][0],x['start'][-2][0],x['accepted'],x['B'][1],x['E'][1],
                            first('first_known_to_X'),first('root_known_to_X'),first('first_addr_known_to_X'),x['last_addr_transition_ps'],
                            len(x['unknown_addr_bits']),len(x['roots']),' '.join(map(str,x['unknown_addr_bits'])),' '.join(x['roots']),x.get('matched_full','')])
                print(kind, x['first_known_to_X'],x['first_addr_known_to_X'],[(k,v['kind'],v['addr_bits'],v.get('O'),v.get('O_truth')) for k,v in x['roots'].items()] if style=='BASE' else 'same')
                calls+=[d/mode/style/f for f in ['samples.txt','control.txt','events.txt','prefix.json']]
    write(save/'drivers.json',fac)
    stamp(save,[Path(__file__),A/'lib_address.py',*calls])
if __name__=='__main__':main(A/sys.argv[1],A/sys.argv[2])
