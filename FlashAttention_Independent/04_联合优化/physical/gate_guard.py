"""Guard-corrected timing runs. Extends gate.py with the equal-score oracle and ID 147."""
from pathlib import Path
import argparse,sys,re,json,os,shutil,traceback,hashlib
import numpy as np
from xrun import HERE,ROOT,BASE,HIST,SRC,LIBS,EXTRA,TRANSPORT,run,trim,stamp,digest
sys.path.insert(0,str(BASE))
import generate
from check_bus import expected_bus
from annotations import check as annotation_check
sys.path.insert(0,str(HERE.parent/'numeric'))
import model

HREF=HIST/'timing'/(HIST/'timing/350_slow.selected').read_text().strip()
TIMES=['slow','fast','slow-extra','fast-extra','slow-paired','fast-paired']
def must(condition,msg):
    if not condition: raise ValueError(msg)

def timed(out,step,cmd):
    return run(out,step,['/usr/bin/time','-v','-o',step+'.usage',*cmd],timeout=2100)

def read_config(args):
    src=args.src.resolve()
    cfg=src.parent/'config.json'
    if args.frozen:
        info={'cycles':350,'first':210,'recipe':{'mode':'base2'},
              'order':[32*g+4*r+j for g in range(2) for j in range(4) for r in range(8)]}
    else:
        info=json.loads(cfg.read_text())
        for path,sha in info['sha256'].items():
            must(digest(src/path)==sha,'source mismatch '+path)
    must((BASE/'design.xdc').read_bytes()==(src/'design.xdc').read_bytes(),'XDC mismatch')
    must((BASE/'synth.f').read_bytes()==(src/'synth.f').read_bytes(),'sources mismatch')
    seq=info['order']
    must(sorted(seq)==list(range(64)),'producer order')
    writes=[]
    for z in range(64):
        wr=max(writes[-1]+1 if writes else 194,info['first']+2*seq.index(z))
        writes.append(wr)
    must(writes[-1]==info['cycles'],'unexpected cycle count')
    info['writes']=writes
    info['short']=args.short
    return info

def reference(out,info):
    cycles=info['cycles']
    baseplan=(BASE/'data/gate.txt').read_text()
    must(baseplan==(HREF/'plan.txt').read_text(),'historical plan changed')
    plan=[tuple(map(int,l.split())) for l in baseplan.replace('583 349',f'583 {cycles-1}').splitlines()[1:]]
    frames,_=generate.inputs()
    if info['short']:
        plan=[(0,0),(2,0),(569,127),(1232,0)]
        if info['recipe']['mode']=='wide_eq':
            plan.insert(1,(147,0))
        unequal=ROOT/'02_数值计算/audit/unequal/base2'
        tail=b''.join(generate.read_mem(unequal/(k+'.mem')) for k in 'qkv')
    x_raw=b''.join(frames[k] if k!=1232 else tail for k,_ in plan)
    x=np.frombuffer(x_raw,'>u2').reshape(-1,3,16,32).astype(np.int64)
    num=info['recipe']['mode']
    must(num in {'base2','u10','curve10','curve10_u10','fine','fine_u10','wide','wide_eq'},'unknown mode '+num)
    exp='base2' if num=='u10' else 'wide_eq' if num=='wide_eq' else num.split('_')[0]
    drop=11 if num in ('wide','wide_eq') else 10 if num.endswith('u10') else 0
    y=model.integer(x,exp,drop)
    if num=='wide_eq' and info['short']:
        # An independent, discriminating half-tie. Check equal scores and V sum explicitly.
        q,k,v=x[1]
        score=q@k.T
        must(np.all(score==score[:,:1]) and np.all(v.sum(0)==8),'ID 147 no longer the half-tie fixture')
        must(np.all(y[1]==0) and np.all(model.integer(x[1:2],'wide',11)==1),'guard oracle insensitive')
    y_raw=y.astype('>u2').tobytes()
    if num=='base2':
        must(y_raw==generate.reference(x_raw),'independent BASE2 reference discrepancy')
    (out/'plan.txt').write_text(f'{len(plan)}\n'+''.join(f'{k} {c}\n' for k,c in plan))
    (out/'input.mem').write_bytes(generate.mem(x_raw))
    if not info['short']:
        must(bytes.fromhex((HREF/'input.mem').read_text())==x_raw,'gate input changed')
    expected_lines=[]
    frameout=b''
    for i,(k,cut) in enumerate(plan):
        xrow=x_raw[i*3072:(i+1)*3072]
        yrow=y_raw[i*1024:(i+1)*1024]
        if not cut: frameout+=yrow
        for t,(cyc,wr,addr,value) in enumerate(expected_bus(xrow,yrow)):
            if wr: cyc=info['writes'][t-192]
            if cut and cyc>cut: break
            expected_lines.append(f'{i} {k} {cyc} {wr} ff {addr:022x} {value:032x}\n')
    (out/'expected_bus.txt').write_text(''.join(expected_lines))
    (out/'expected.mem').write_bytes(generate.mem(frameout))
    guarded=info['short'] and num=='wide_eq'
    must(len(frameout)==(4 if guarded else 3 if info['short'] else 6)*1024,'completion plan')
    # Only adapt the RTL parameter name and expected end cycle. Preserve all checks and timings.
    original=(HREF/'bench.sv').read_text()
    must(original.count('350')==3 and original.count('.POLICY(0),.ORDERED(0)')==1,'unexpected bench')
    bench=original.replace(',.POLICY(0),.ORDERED(0)','').replace('350',str(cycles))
    if info['short']:
        bench=bench.replace('n!=8','n!=5' if guarded else 'n!=4').replace(
            'Eight attempts, two discarded partial transactions, six committed frames.',
            'Five attempts, one aborted frame and four completions.' if guarded else
            'Four attempts, one aborted frame and three completions.')
    (out/'bench.sv').write_text(bench)
    shutil.copyfile(HREF/'sample.svh',out/'sample.svh')
    (out/'config.json').write_text(json.dumps(info,indent=2))
    must(digest(BASE/'tb/simple_sram_8port.v')==digest(HREF/'simple_sram_8port.v'),'SRAM mismatch')
    must(digest(SRC/'glbl.v')==digest(HREF/'glbl.v'),'GSR mismatch')
    stamp(out,[Path(__file__),HERE/'xrun.py',HERE.parent/'numeric/model.py',BASE/'integer.py',BASE/'check_bus.py',
               BASE/'generate.py',BASE/'data/qkv.u16be.gz',BASE/'data/gate.txt',HREF/'bench.sv',HREF/'sample.svh',
               out/'expected.mem',out/'expected_bus.txt',out/'config.json'])

def samples(file):
    # Compare both observations for every input/control and every enabled payload.
    lines=file.read_text().lower().splitlines()
    result=[]
    for idx,line in enumerate(lines):
        tag,time,rst,start,busy,done,wr,en,addr,wd,rd=line.split()
        must(tag==('b' if idx%2==0 else 'e') and int(time)==481000+14000*(idx//2)+2000*(idx%2),
             f'bad sampling phase {line}')
        must(en in ('00','ff') and re.fullmatch('[01]{5}',rst+start+busy+done+wr),f'unknown control {line}')
        must(not (wr=='1' and en!='ff'),'orphan write '+line)
        active='' if en=='00' else addr+(wd if wr=='1' else rd)
        must(not re.search('[xz]',active),f'unknown active data {line}')
        check=(rst,start,busy,done,wr,en,active)
        if idx%2: must(check==result[-1],f'boundary change {line}')
        result.append(check)
    must(len(result)>=2000,'missing samples')
    return result

def validate(root,out,sim,mode):
    errors=re.findall(r'(?im)^.*(?:\b(?:fatal|error|fail):|timing violation|BOUNDARY_CHANGE|\$(?:setup|hold|width|period|recrem)).*$',sim)
    must(not errors,'simulator: '+str(errors[:3]))
    cfg=json.loads((root/'config.json').read_text())
    starts,complete,aborts=((5,4,1) if cfg['recipe']['mode']=='wide_eq' else (4,3,1)) if cfg['short'] else (8,6,2)
    must(sim.count(f'FINISHED completed={complete} aborted={aborts}')==1,'missing completion')
    for label,n in [('START',starts),('ABORT',aborts),('RESULT',complete),('BUSY_RISE',starts),('DONE_RISE',complete)]:
        must(len(re.findall('^'+label+' ',sim,re.M))==n,f'wrong {label} count')
    actual=(out/'bus.txt').read_text().lower().splitlines()
    target=(root/'expected_bus.txt').read_text().splitlines()
    for i,(got,want) in enumerate(zip(actual,target)):
        must(got.split()==want.split(),f'bus[{i}] got {got}, expected {want}')
    must(len(actual)==len(target),f'bus count {len(actual)}/{len(target)}')
    words=bytes.fromhex((out/'output.mem').read_text())
    must(words==bytes.fromhex((root/'expected.mem').read_text()),'SRAM readback mismatch')
    observed=samples(out/'samples.txt')
    if mode!='rtl':
        rtl=samples(root/'rtl/samples.txt')
        for i,(got,want) in enumerate(zip(observed,rtl)):
            must(got==want,f'sample {i} {got} expected {want}')
        # At $finish a passive boundary sampler in a different always block
        # can execute once more than its peer. Every edge must still match.
        must(len(observed)//2==len(rtl)//2,'edge count mismatch')
    return dict(completed=complete,aborted=aborts,beats=len(target),words=len(words)//2,
                samples=len(observed),output_sha256=hashlib.sha256(words).hexdigest())

def run_mode(root,src,models,mode,threads):
    out=root/mode
    out.mkdir()
    files=[]
    for name in ['bench.sv','sample.svh','plan.txt','input.mem']:
        shutil.copyfile(root/name,out/name)
        files.append(out/name)
    sram=BASE/'tb/simple_sram_8port.v'
    files.append(sram)
    result={'mode':mode,'status':'FAIL'}
    try:
        if mode=='rtl':
            sources=[src/n for n in (src/'synth.f').read_text().splitlines()]
            stamp(out,files+sources)
            timed(out,'compile',['iverilog','-g2012','-DRTL','-DEXP=1','-s','check_course','-o','sim',*sources,sram,'bench.sv'])
            sim=timed(out,'simulate',['vvp','-N','sim'])
            (out/'sim').unlink()
        else:
            net=models/('post_func.v' if mode=='func' else 'post_time.v')
            files+=[net,SRC/'glbl.v']
            opts=[]
            if mode in TIMES:
                fast=mode.startswith('fast')
                sdf=models/('post_time_fast.sdf' if fast else 'post_time.sdf')
                files.append(sdf)
                audit=json.loads((root/'annotations.json').read_text())['fast' if fast else 'slow']
                must(audit['sha256']==digest(sdf),'SDF changed after audit')
                result.update(sdf_syntax=audit['syntax'],runtime_coverage='UNPROVEN')
                raw=sdf.read_bytes()
                result.update(sdf_paren_delta=raw.count(b'(')-raw.count(b')'),
                              interconnect=raw.count(b'(INTERCONNECT '),iopath=raw.count(b'(IOPATH '))
                del raw
                opts=['-sdfmin' if fast else '-sdfmax','/check_course/dut='+str(sdf),*TRANSPORT]
                if '-' in mode: opts+=EXTRA
                if mode.endswith('paired'): opts+=['-pulse_e','0']
            stamp(out,files)
            timed(out,'net_compile',['xvlog',net,SRC/'glbl.v'])
            timed(out,'compile',['xvlog','--sv',sram,'bench.sv'])
            libs=LIBS if mode in TIMES else ['-L','unisims_ver',*LIBS[2:]]
            elab=timed(out,'elaborate',['xelab','work.check_course','work.glbl',*libs,*opts,'-s','test','-mt',str(threads)])
            success=elab.count('SDF backannotation was successful')
            result.update(annotations=success,elab_warnings=len(re.findall(r'^WARNING:',elab,re.M)))
            must(success==int(mode in TIMES),'unexpected annotation count')
            warnings=re.findall(r'(?m)^(?:CRITICAL )?WARNING:.*$',elab)
            must(all('[XSIM 43-3431]' in w for w in warnings),f'elaboration warning {warnings[:3]}')
            sim=timed(out,'simulate',['xsim','test','-runall'])
            must('Time resolution is 1 ps' in sim,'time resolution')
            result.update(sim_warnings=len(re.findall(r'^WARNING:',sim,re.M)))
        result.update(validate(root,out,sim,mode))
        result['status']='SAMPLES_PASS_ONLY' if mode in TIMES else 'PASS'
    except Exception as ex:
        result['error']=str(ex)
        (out/'diagnosis.log').write_text(traceback.format_exc())
    finally:
        for usage in out.glob('*.usage'):
            peak=re.search(r'Maximum resident set size \(kbytes\): (\d+)',usage.read_text())
            if peak: result[usage.stem+'_rss_kib']=int(peak.group(1))
        trim(out)
        (out/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
        print(json.dumps(result,ensure_ascii=False),flush=True)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--src',type=Path,required=True)
    p.add_argument('--models',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--runs',nargs='*',choices=['func']+TIMES,default=[])
    p.add_argument('--threads',type=int,choices=[2,3,4],default=4)
    p.add_argument('--frozen',action='store_true',help='standard 350-cycle BASE2 schedule only')
    p.add_argument('--short',action='store_true',help='sample, full scale, abort at 127, unequal-tail restart')
    args=p.parse_args()
    info=read_config(args)
    src=args.src.resolve()
    root=args.out.resolve()
    models=args.models.resolve() if args.models else None
    if args.runs:
        must(models is not None,'provide netlist/SDF directory')
        dcp=src.parent/'ooc/result.dcp'
        if not args.frozen:
            ooc=json.loads((src.parent/'ooc/inputs.json').read_text())
            must(ooc['sha256']==info['sha256'] and ooc['EXP_MODE']==1,'OOC sources')
            must(digest(dcp)==(models/'input.sha256').read_text().split()[0],'DCP provenance')
            info['dcp']=digest(dcp)
        else:
            for line in (BASE/'data/historical_exports.sha256').read_text().splitlines():
                h,n=line.split()
                must(digest(models/n)==h,f'historical hash {n}')
        info['model_dir']=str(models)
    root.mkdir(parents=True)
    reference(root,info)
    if set(args.runs).intersection(TIMES):
        annotation_check(models,root)
    results=[]
    for mode in ['rtl',*args.runs]:
        result=run_mode(root,src,models,mode,args.threads)
        results.append(result)
        (root/'summary.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
        if mode=='rtl' and result['status']!='PASS': break
    if any(r['status']=='FAIL' for r in results): raise SystemExit(1)
    if any(r.get('sdf_syntax')=='OPEN_EOF' for r in results): raise SystemExit(2)
if __name__=='__main__': main()
