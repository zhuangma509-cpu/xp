"""重建数值证据。运行 python3 -B run.py --out 尚不存在的目录。"""
import argparse
from collections import defaultdict
import csv
import hashlib
import platform
import sys
from pathlib import Path
import numpy as np
from model import ROOT, HERE, COURSE, DESIGNS, H, L, evaluate, rne
from targets import target
from evidence import width_table,coverage,crossing,trace,scalar_check,lane_summary
from experiments import stages,scans,paired
import pressure

sys.path.insert(0,str(ROOT/'common/golden'))
import reference as ref


def sha(b):
    return hashlib.sha256(b).hexdigest()


def groups(meta):
    use={}
    use['all']=np.arange(len(meta))
    use['teacher']=np.array([0])
    use['unique']=np.sort(np.unique([m['sha'] for m in meta],return_index=True)[1])
    assert len(use['unique'])==1198
    groups=defaultdict(list)
    for i,row in enumerate(meta):
        groups['suite_'+row['suite']].append(i)
        if row['suite']=='scales':
            groups[row['name'].rsplit('_',1)[0]].append(i)
    use.update({k:np.array(v) for k,v in groups.items()})
    with (ref.ARCHIVE/'official.csv').open() as f:
        official=list(csv.DictReader(f))
        ids=[int(r['id']) for r in official]
        assert len(ids)==240 and all(meta[i]['sha']==r['sha'] for i,r in zip(ids,official))
    use['official240']=np.array(ids)
    use['fresh']=np.arange(584,1200)
    return use


def csv_out(dest,rows):
    with dest.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def dump(path,x):
    assert x.min()>=0 and x.max()<=L
    with path.open('xb') as f:
        f.write(x.astype('>u2').tobytes())


def archive_hashes():
    paths=[]
    for line in (ROOT/'00_总控/验收证据/教师原件.sha256').read_text().splitlines():
        digest,path=line.split()
        file=(ROOT/path).resolve()
        assert digest==sha(file.read_bytes())
        paths.append(file)
    paths += [ROOT/'00_总控/验收证据/数值复算.csv',ROOT/'common/golden/reference.py',
              ref.BASE/'integer.py',ref.BASE/'synth.f',ref.BASE/'data/qkv.u16be.gz',ref.BASE/'data/vectors.csv']
    paths += [ref.BASE/p for p in (ref.BASE/'synth.f').read_text().splitlines()]
    paths += [ref.ARCHIVE/p for p in ['base2.mem','lut.mem','ideal.mem','official.csv','coverage.csv','pairs.csv']]
    paths += [HERE/p for p in ['model.py','targets.py','experiments.py','evidence.py','run.py','pressure.py']]
    return ''.join(f'{sha(path.read_bytes())}  {path.relative_to(COURSE)}\n' for path in paths)


def public_check(x,t,real,tables):
    # 所有独立量都计算完后才与公共入口、冻结规格和历史口径比对。
    a,b=ref.mathematical(x)
    assert np.array_equal(t,b) and np.array_equal(real,a)
    assert t.astype('>u2').tobytes()==bytes.fromhex((ref.ARCHIVE/'ideal.mem').read_text())
    for mode in ['base2','lut']:
        got=evaluate(x,**DESIGNS[mode])
        known=ref._spec.evaluate(x,mode)
        used=0
        for k,v in {'S0':got['S'][...,:8],'S1':got['S'][...,8:],
                    'P0':got['P'][...,:8],'P1':got['P'][...,8:],
                    **{k:got[k] for k in ('A','D1','D2','U1','U2','U','D','out')}}.items():
            np.testing.assert_array_equal(known[k],v)
            used+=v.size
        assert got['out'].astype('>u2').tobytes()==bytes.fromhex((ref.ARCHIVE/f'{mode}.mem').read_text())
        print('freeze_and_archive',mode,'12 fields',used,'mismatches 0')
    with (ROOT/'00_总控/验收证据/数值复算.csv').open() as f:
        rows=list(csv.DictReader(f))
    for old in rows:
        current=next(row for row in tables['metrics'] if row['dataset']=='public' and
                     row['mode']==old['mode'] and row['group']==old['group'])
        for k in set(old)-{'group','mode'}:
            assert float(current[k])==float(old[k]),(k,current,old)
    print('historical_metrics',len(rows),'rows exact')


def record_metrics(tables,table,group,mode,bins,y,real,t,pre=None,base=None):
    for label,ix in bins.items():
        row=dict(dataset=group,mode=mode,group=label,**ref.metrics(y[ix],real[ix],t[ix],ix))
        if pre is not None:
            e=pre[ix]-real[ix]
            ae=np.abs(e)
            i,r,c=np.unravel_index(ae.argmax(),ae.shape)
            row.update(pre_mae=ae.mean(),pre_rmse=np.sqrt(np.mean(e**2)),pre_bias=e.mean(),
                       pre_p99=np.quantile(ae,.99,method='higher'),pre_max=ae.max(),
                       pre_id=ix[i],pre_row=r,pre_col=c)
        if base is not None:
            row.update(paired(y[ix],base[ix],t[ix]))
        tables[table].append(row)


def factorial(tables,group,label,bins,ys,t,real):
    # (0,0),(1,0),(0,1),(1,1) 分别代表基线、仅 X、仅 Y、联合。
    b,x,y,u=ys
    for name,ix in bins.items():
        row=dict(dataset=group,study=label,group=name,words=t[ix].size)
        for what,goal in [('code',t),('real',real*256)]:
            ea,eb,ec,ed=[np.abs(z[ix]-goal[ix]) for z in ys]
            interaction=ed-eb-ec+ea
            scale=256 if what=='real' else 1
            for key,delta in [('x',eb-ea),('y',ec-ea),('x_after_y',ed-ec),
                              ('y_after_x',ed-eb),('joint',ed-ea),('interaction',interaction)]:
                row[f'{what}_{key}']=delta.mean()/scale
            row[f'{what}_interaction_abs']=np.abs(interaction).mean()/scale
            row[f'{what}_joint_regress']=np.count_nonzero(ed>ea)
            row[f'{what}_joint_improve']=np.count_nonzero(ed<ea)
        row.update(paired(u[ix],b[ix],t[ix]))
        tables['factorial'].append(row)
    for comp,pred,base in [('x',x,b),('y',y,b),('joint',u,b),('x_after_y',u,y),('y_after_x',u,x)]:
        delta=np.abs(pred-t)-np.abs(base-t)
        fdelta=delta.sum((1,2))
        for kind,index in [('worst',np.argmax),('best',np.argmin)]:
            i,r,c=np.unravel_index(index(delta),delta.shape)
            f=index(fdelta)
            tables['extremes'].append(dict(dataset=group,study=label,comparison=comp,direction=kind,
                                          id=i,row=r,col=c,from_code=base[i,r,c],to_code=pred[i,r,c],
                                          target=t[i,r,c],increase=delta[i,r,c],frame_id=f,
                                          frame_mae_increase=fdelta[f]/512))


def run_set(out,group,x,bins,tables):
    public=group=='public'
    real,t=target(x,'row',group,tables['half'],tables['half_points'])
    dump(out/f'ideal_target.{group}.u16be',t)
    small={k:v for k,v in bins.items() if not k.startswith('scale_')}
    base=evaluate(x)
    pred=base['out']
    for style in ('row','online','lut_clip','base2_clip','base2_firstzero','curve10_firstzero'):
        yraw,y=(real,t) if style=='row' else target(x,style,group,tables['half'])
        if style=='online':
            assert np.array_equal(y,t)
            print(group,'online_float64_raw_code_max_delta',np.abs(yraw-real).max()*256)
        record_metrics(tables,'stages',group,style,small,y,real,t,yraw,pred)
    for name,(y,pre) in stages(x,base):
        record_metrics(tables,'stages',group,name,small,y,real,t,pre,pred)
        for m in ('base2','lut','ideal','curve10'):
            if name==m+'_merge':
                assert np.array_equal(y,evaluate(x,pmode=m)['out'])
    ys={}
    for name,cfg in {**DESIGNS,'ideal_q15':dict(pmode='ideal')}.items():
        z=evaluate(x,**cfg)
        y=z['out']
        ys[name]=y
        drop=cfg.get('block',0)
        if name in DESIGNS:
            dump(out/f'{name}.{group}.u16be',y)
        record_metrics(tables,'metrics',group,name,bins,y,real,t,base=pred)
        tables['coverage'].append(coverage(z,group,name,drop))
        idx=[0,1,2,552,568,832,938,987,1072,1078,1199] if public else list(range(len(x)))
        scalar_check(x,z,cfg.get('pmode','base2'),drop,idx)
        if public:
            tables['exchange'].extend(crossing(x,z,t,name))
            points={(938,12,2),(552,0,0),(568,0,0)}
            for diff in [np.abs(y-t),np.abs(y-t)-np.abs(pred-t),2*z['U']/z['D']-L]:
                points.add(tuple(np.unravel_index(diff.argmax(),diff.shape)))
        else:
            points={(i,0,0) for i in idx}|{(31,0,c) for c in range(6,9)}
            for i in idx:
                record_metrics(tables,'stress_per_frame',group,name,{str(i):np.array([i])},y,real,t,base=pred)
        for pos in sorted(points):
            summary,details=trace(group,name,x,z,real,t,pos)
            tables['traces'].append(summary)
            tables['terms'].extend(details)
        print(group,name,'mae',np.abs(y-t).mean(),'max',np.abs(y-t).max(),'scalar_check',len(idx)*512)
    for mode,joint in [('ideal','ideal_q15'),('curve10','curve10'),('lut','lut')]:
        pp=evaluate(x,pmode=mode,amode='base2')['out']
        aa=evaluate(x,amode=mode)['out']
        for key,outcome in [('P',pp),('A',aa)]:
            record_metrics(tables,'metrics',group,mode+'_'+key,bins,outcome,real,t,base=pred)
        factorial(tables,group,mode+'_P_A',bins,[pred,pp,aa,ys[joint]],t,real)
    factorial(tables,group,'curve10_u10',bins,
              [pred,ys['curve10'],ys['u10'],ys['curve10_u10']],t,real)
    for mode,cfg in scans():
        z=evaluate(x,**cfg)
        y=z['out']
        if public:
            if cfg in DESIGNS.values():
                k=next(k for k,opt in DESIGNS.items() if opt==cfg)
                np.testing.assert_array_equal(y,ys[k])
            tables['parameters'].append(dict(mode=mode,exp=cfg.get('pmode','base2'),
                                            **{k:cfg.get(k,0) for k in
                                               ['q','k','v','score','p','a','den','num','block']}))
        record_metrics(tables,'width_scan',group,mode,small,y,real,t,base=pred)
    if public:
        public_check(x,t,real,tables)


def main(out):
    assert __debug__,'不要用 python -O'
    out.mkdir(parents=True,exist_ok=False)
    print('Python',platform.python_version(),'NumPy',np.__version__)
    tables=defaultdict(list)
    tables['widths']=width_table()
    tables['lanes']=list(lane_summary())
    x,meta=ref.public()
    assert len(x)==1200 and len(set(m['sha'] for m in meta))==1198
    stress,names=pressure.make()
    dump(out/'stress.qkv.u16be',stress)
    for i,(frame,label) in enumerate(zip(stress,names)):
        digest=sha(frame.astype('>u2').tobytes())
        assert all(digest!=m['sha'] for m in meta)
        tables['stress_inputs'].append(dict(id=i,name=label,sha256=digest))
    run_set(out,'stress',stress,{'all':np.arange(len(stress))},tables)
    run_set(out,'public',x,groups(meta),tables)
    for name,rows in tables.items():
        csv_out(out/(name+'.csv'),rows)
    (out/'sources.sha256').write_text(archive_hashes())
    sums=''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in sorted(out.iterdir()))
    (out/'SHA256SUMS').write_text(sums)
    print('PASS',len(tables['parameters']),'scan configurations',len(tables['metrics']),
          'group metrics',len(tables['traces']),'sample traces')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,required=True)
    main(ap.parse_args().out)
