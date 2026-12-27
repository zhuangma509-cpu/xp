"""Boundary accounting independent from process status. Never equate backannotation or exit 0 with success."""
from common_native import *
def rows(p):return [l.lower().split() for l in p.read_text().splitlines()] if p.exists() else []
def firstdiff(a,b):
    for j,(x,y) in enumerate(zip(a,b)):
        if x!=y:return dict(index=j,got=x,expected=y)
    if len(a)!=len(b):
        i=min(len(a),len(b));return dict(index=i,got=a[i] if i<len(a) else None,expected=b[i] if i<len(b) else None)
def assess(tag,mode,base,folder,sim,result):
    core,kind,P=part(tag); c=CYC[core]
    bad=[]
    def check(cond,reason):
        if not cond and reason not in bad:bad.append(reason)
    fmt=r'(?im)^.*(?:\b(?:fatal|error|fail)(?:\b|:)|timing violation|BOUNDARY_CHANGE|\$(?:setup|hold|width|period|recrem|recovery|removal)).*$'
    neg=re.findall(fmt,sim)
    warnings=re.findall(r'(?im)^(?:critical )?warning:.*$',sim)
    result.update(negative_count=len(neg),negative_lines=neg[:8],warnings=warnings[:8],warning_count=len(warnings))
    check(not neg,'negative simulation log')
    check(not warnings,'simulation warning requires review')
    check(sim.count(f'CLOCK period_ps={P} start_ps=168000')==1,'clock')
    if mode!='rtl':
        check('Time resolution is 1 ps' in sim and 'SW Build 6299465' in sim,'tool timing/version')
    if kind!='bare':
        from host import assess_shell
        assess_shell(tag,mode,base,folder,sim,result,check)
    else:
        n=5 if core not in ('B8','exact304') else 4
        plan=rows(base/'plan.txt')
        check(plan[0]==[str(n)] and len(plan)==n+1,'plan')
        t0=168000+P//2; e1=t0+27*P
        check(sim.count(f'START 0 0 0 {e1-P+2000}')==1,'first start at +2ns')
        check(sim.count(f'FINISHED completed={n-1} aborted=1')==1 and sim.count('FINISHED')==1,'incomplete')
        for label,count in [('START',n),('ABORT',1),('RESULT',n-1),('BUSY_RISE',n),('DONE_RISE',n-1)]:
            check(len(re.findall('^'+label+' ',sim,re.M))==count,label+' count')
        for j,(k,cut) in enumerate(plan[1:]):
            check(len(re.findall(f'^START {j} {k} {cut} [0-9]+$',sim,re.M))==1,'START plan')
            if cut=='0':
                check(len(re.findall(f'^RESULT {j} {k} {c} 64 64 64 64 {c} [0-9]+$',sim,re.M))==1,'RESULT plan')
            else:check(len(re.findall(f'^ABORT {j} {k} {cut} [0-9 ]+$',sim,re.M))==1,'ABORT plan')
        a=rows(folder/'bus.txt');b=rows(base/'expected_bus.txt')
        result.update(bus_beats=len(a),expected_beats=len(b),first_bus_difference=firstdiff(a,b))
        check(a==b and len(b)==(n-1)*256+126,'bus or count')
        a=rows(folder/'output.mem');b=rows(base/'expected.mem')
        result.update(words=len(a),expected_words=len(b),first_word_difference=firstdiff(a,b))
        check(a==b and len(b)==(n-1)*512,'readback or count')
        if a==b:result.update(output_sha256=hashlib.sha256(bytes.fromhex(''.join(q[0] for q in a))).hexdigest())
        observed=rows(folder/'samples.txt')
        ref=rows(base/'rtl/samples.txt') if mode!='rtl' else observed
        index=None
        def significant(q):
            return q[:8]+([] if q[7]=='00' else [q[8],q[9 if q[6]=='1' else 10]])
        for i,q in enumerate(observed):
            error=[]
            if len(q)!=11 or q[0]!='be'[i%2] or int(q[1])!=t0+22*P-2000+(i//2)*P+2000*(i%2):error.append('phase')
            if q[7] not in ('00','ff') or not re.fullmatch('[01]{5}',''.join(q[2:7])):error.append('control')
            if q[6]=='1' and q[7]!='ff':error.append('orphan write')
            if q[7]!='00' and re.search('[xz]',''.join(significant(q)[8:])):error.append('active X/Z')
            if i%2 and significant(q)[2:]!=significant(observed[i-1])[2:]:error.append('B/E change')
            if i>=len(ref) or significant(q)!=significant(ref[i]):error.append('RTL difference')
            if error and index is None:
                index=i;j=i-i%2
                edge=int(q[1])+(0 if i%2 else 2000)
                result.update(first_difference=dict(index=i,causes=error,ps=int(q[1]),edge_ps=edge,
                    first_frame_cycle=(edge-e1)//P+1 if e1<=edge<e1+c*P else None,
                    actual_BE=observed[j:j+2],rtl_BE=ref[j:j+2]))
            for reason in error:check(False,reason)
        result.update(boundaries=len(observed),first_idle_address_X=next((q for q in observed if q[7]=='00' and re.search('[xz]',q[8])),None),
              expected_boundaries=len(ref),reset_release_ps=t0+21*P+2000,start_ps=e1-P+2000,acceptance_ps=e1)
        check(len(observed)==len(ref) and len(observed)>=2000,'sample count')
        check(len(observed)%2==0,'partial boundary')
    result['failures']=bad
    if bad:raise ValueError(str(bad))
