from common_native import *
def export(tag,d):
    a=R1/tag; p=a/'final.dcp'; conf=read(a/'done.json')
    assert conf['rc']==0 and conf['completed'] and conf['final_sha256']==digest(p)
    core,kind,period=part(tag)
    b=N.parent/'physical'
    plan=read(b/'plan.json')
    job,=[j for j in plan['jobs'] if j['point']==tag and j['round']=='r1']
    assert job['designated'] and job['threads']==4 and b/job['dcp']==p
    assert job['core']==core and job['scope']==kind and job['ns']*1000==period and plan['EXP_MODE']==1
    spec=plan['cores'][core]
    assert spec['nine']==identity(tag)['nine_sources']
    assert all(digest(a/f)==h for f,h in spec['hashes'].items())
    assert digest(a/'design.xdc')==plan['constraints'][job['period']]['sha256']
    if kind!='bare':assert digest(a/'shell.sv')==digest(SHELL[kind])
    xdc=(a/'reopen/active.xdc').read_text()
    for typ in ('input','output'):
        for bound in ('min','max'):assert f'set_{typ}_delay -clock clk -{bound} 2.000 ' in xdc
    stamp(d,[N/'export.tcl',N/'export.py',N/'common_native.py',N/'libraries.sha256',b/'plan.json',p,a/'design.xdc',a/'done.json',a/'reopen/active.xdc',*sources(tag)])
    txt=execute(d,'export',['vivado','-mode','batch','-source',N/'export.tcl','-tclargs',p,job['top'],job['ns']])
    assert f'DONE export {p}' in txt and 'SW Build 6299465' in txt
    m=d/'models'
    dcp=digest(p)
    assert dcp==conf['final_sha256']==(m/'input.sha256').read_text().split()[0]
    models={f:digest(m/f) for f in ('post_time.v','post_func.v','post_time.sdf','post_time_fast.sdf','ff.tsv')}
    for f in ('post_time.v','post_func.v'):
        code=(m/f).read_text()
        assert re.search('(?m)^module '+job['top']+r'\b',code)
        assert not re.search(r'(?m)^\s*(?:initial\s*)?\$sdf_annotate\s*\(',code)
    save(d/'export.json',dict(job=job,nine_sha256=spec['nine'],dcp_sha256=dcp,models=models,
            xdc_sha256=digest(a/'design.xdc'),reopen_xdc_sha256=digest(a/'reopen/active.xdc')))
    snapshot(d)
if __name__=='__main__':export(sys.argv[1],N/'runs'/sys.argv[1])
