"""Same-checkpoint forensic audit. A successful return never upgrades the main matrix."""
from review import *
O=F/'04_联合优化'
def frames(p):
    s=text(p)
    chk('Segmentation fault' in s,'event was not a segfault',p)
    hits=re.findall(r'libxv_\w+\.so\((.*)\) \[0x[0-9a-f]+\]',s)
    chk(len(hits)>=3,'stack missing frames')
    return hits[:3]
def parse_diag(job):
    a=job['archive']
    d=D/job['id']
    old=O/(a['path']+'.dcp')
    h=sha(old)
    archive_stack=O/a['log']
    chk(sha(archive_stack)==a['sha256'] and h==a['route_dcp'],'archive hash')
    historic=frames(archive_stack)
    chk(a['method'] in historic[2] and 'getInstanceLH() const+0x9' in historic[0] and 'HAPSRouteMgr::route' in historic[1] and '+0x3b24' in historic[1],'historic event mismatch')
    hist=timing(O/a['path']/'route_timing.rpt')
    chk(float(a['WNS'])==hist['WNS'] and float(a['WHS'])==hist['WHS'] and int(a['setup_bad'])==hist['setup_bad'],'archive timing')
    chk(sha(d/'route.dcp')==h and sha(d/'fault.tcl')==sha(D/'fault.tcl'),'copy hash')
    ck=data(d/'command.json')
    chk(ck['cmd']==job['cmd'] and ck['inputs']==sha(d/'inputs.sha256'),'launch')
    done=data(d/'done.json')
    out=dict(route_dcp=h,old_method=a['method'],rc=done['rc'],old_top=' | '.join(historic))
    log=text(d/'console.log')
    chk(done['console_sha256']==sha(d/'console.log') and done['route_sha256']==h,'post run hashes')
    threads,method=job['cmd'][-2:]
    chk('Vivado v2025.2' in log and 'SW Build 6299465' in log and f'DIAG_THREADS {threads}' in log.splitlines(),'version or threads')
    arg={'standard':'-directive Default','pin':'-critical_pin_opt','place':'-placement_opt','route':'-routing_opt','restruct':'-restruct_opt','critical':'-critical_cell_opt'}[method]
    chk('Command: phys_opt_design '+arg in log.splitlines(),'wrong invocation',arg)
    before=d/'before'
    active(before,float(a['ns']))
    checks(before)
    pre=timing(before/'route_timing.rpt')
    chk(pre==hist and route(before)['route_ok'],'input timing or routing changed')
    out.update({f'before_{k}':x for k,x in pre.items()})
    before_v=resources(before)
    chk(all(int(a[k])==before_v[k] for k in ['LUT','FF','DSP','Slice','logic','LUTRAM','SRL']),'initial resources')
    out.update({f'before_{k}':x for k,x in before_v.items()})
    oldlog=text(old.parent/'console.log').split('Command: phys_opt_design -directive Default')[-1]
    opt=log.split('DIAG_BEGIN '+method+'\n',1)[-1]
    first=r'Phase 1 Physical Synthesis Initialization \| Checksum: (\w+)'
    match=re.findall(first,opt)
    out['checksum_before']=match[0] if match else ''
    out['checksum_original']=once(first,oldlog)
    out['same_initial_checksum']=out['checksum_before']==out['checksum_original']
    out['warnings']=' | '.join(x[:250] for x in opt.splitlines() if x.startswith(('WARNING: [Vivado_Tcl','CRITICAL WARNING:','ERROR:')))
    if not done['completed']:
        if done.get('crashes'):
            file,=done['crashes'].keys()
            chk(sha(d/file)==done['crashes'][file],'stack hash')
            stack=frames(d/file)
            out.update(state='SEGFAULT',top=' | '.join(stack),same_stack=stack==historic,
                       same_leaf=stack[:2]==historic[:2],branch=stack[2].split('::')[0],stack_hash=done['crashes'][file])
        else:out['state']='OTHER_FAILURE'
        return out
    chk(done['rc']==0 and sha(d/'diagnostic.dcp')==done['final_sha256'],'diagnostic final')
    after=d/'after'
    active(after,float(a['ns']))
    checks(after)
    out.update({f'after_{k}':x for k,x in timing(after/'route_timing.rpt').items()})
    out.update({f'after_{k}':x for k,x in resources(after).items()})
    out.update(route(after),**drc(after))
    out['state']='REOPENED'
    out['diagnostic_dcp']=done['final_sha256']
    end=re.findall(r'Ending Physical Synthesis Task \| Checksum: (\w+)',opt)
    out['checksum_after']=end[-1] if end else ''
    rec=table(opt.split('Summary of Physical Synthesis Optimizations')[-1].split('Ending Physical Synthesis Task')[0])
    out['changes']=' | '.join(' '.join(row) for row in rec if len(row)==9 and row[5].isdigit())
    if out['changes']:
        out['optimized_cells_nets']=sum(int(row[5]) for row in rec if len(row)==9 and row[5].isdigit() and row[0]!='Total')
    return out
def faults():
    for j in data(D/'jobs.json'):
        if j['kind']!='fault':continue
        d=D/j['id']
        a=j['archive']
        r=dict(id=j['id'],core=a['name'],threads=j['cmd'][-2],method=j['cmd'][-1],state='STARTED' if d.exists() else 'NOT_STARTED')
        if (d/'done.json').exists():
            try:r.update(parse_diag(j))
            except Exception as e:
                r.update(state='AUDIT_ERROR',failure=str(e))
                traceback.print_exc(file=sys.stderr)
        yield r
if __name__=='__main__':
    rows=list(faults())
    output(rows)
    sys.exit(int(any(r['state']=='AUDIT_ERROR' for r in rows)))
