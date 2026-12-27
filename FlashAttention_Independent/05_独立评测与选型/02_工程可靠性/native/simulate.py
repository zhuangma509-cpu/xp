from common_native import *
from check import assess
def simulate(tag,mode,base):
    out=base/mode
    out.mkdir()
    cfg=read(base/'config.json')
    core,kind,p=part(tag)
    timing=mode not in ('rtl','func')
    res=dict(tag=tag,mode=mode,status='FAIL',start=now(),runtime_arc_coverage='UNPROVEN' if timing else None)
    try:
        print(now(),tag,mode,'start',hardware(),flush=True)
        files=[]
        for f in ['bench.sv','sample.svh','plan.txt','input.mem']+([] if kind=='bare' else ['host.mem','host.svh']):
            shutil.copyfile(base/f,out/f);files.append(out/f)
        sram=[B/'tb/simple_sram_8port.v'] if kind=='bare' else []
        files+=[*sram,N/'simulate.py',N/'check.py',N/'common_native.py',base/'config.json',base/'expected.mem',base/'expected_bus.txt']
        assert cfg['nine_sources']==identity(tag)['nine_sources'] and cfg['period_ps']==p and cfg['tag']==tag
        if mode=='rtl':
            src=sources(tag)
            stamp(out,files+src)
            execute(out,'compile',['iverilog','-g2012','-DRTL','-DEXP=1','-s','check_course','-o','sim',*src,*sram,'bench.sv'])
            sim=execute(out,'simulate',['vvp','-N','sim'])
        else:
            d=N/'runs'/tag
            m=d/'models'
            exp=read(d/'export.json')
            assert exp['dcp_sha256']==digest(R1/tag/'final.dcp')
            res.update(dcp_sha256=exp['dcp_sha256'])
            net=m/('post_time.v' if timing else 'post_func.v')
            assert digest(net)==exp['models'][net.name]
            files+=[net,G,d/'export.json',N/'libraries.sha256',base/'rtl/samples.txt']
            opts=[]
            if timing:
                side,field=mode.split('_')
                assert side in ('slow','fast') and field in ('min','max')
                sdf=m/('post_time_fast.sdf' if side=='fast' else 'post_time.sdf')
                assert digest(sdf)==exp['models'][sdf.name]
                files.append(sdf)
                opts=['-sdf'+field,'/check_course/dut='+str(sdf),'-transport_int_delays','-pulse_int_r','0','-pulse_r','0']
                res.update(sdf_sha256=digest(sdf),sdf_field=field)
            stamp(out,files)
            execute(out,'net_compile',['xvlog',net,G])
            execute(out,'compile',['xvlog','--sv',*sram,'bench.sv'])
            libs=['-L','simprims_ver' if timing else 'unisims_ver','-L','unimacro_ver','-L','secureip']
            elab=execute(out,'elaborate',['xelab','work.check_course','work.glbl',*libs,*opts,'-s','test','-mt','4'])
            ann=elab.count('SDF backannotation was successful')
            warns=re.findall(r'(?m)^(?:CRITICAL )?WARNING:.*$',elab)
            res.update(annotations=ann,elab_warnings=warns[:8])
            sim=execute(out,'simulate',['xsim','test','-runall'])
            assert ann==int(timing) and ('Compiling module '+libs[1]+'.') in elab
            if timing:assert f'SDF backannotation was successful for SDF file "{sdf}", for root module "/check_course/dut".' in elab
            assert all('[XSIM 43-3431]' in q for q in warns),warns[:3]
        assess(tag,mode,base,out,sim,res)
        res['status']='SAMPLES_PASS_ONLY' if timing else 'PASS'
    except Exception as e:
        res.update(error=repr(e))
        (out/'diagnosis.log').write_text(traceback.format_exc())
    finally:
        for f in out.glob('*.usage'):
            m=re.search(r'Maximum resident set size \(kbytes\): (\d+)',f.read_text())
            if m:res[f.stem+'_rss_KiB']=int(m[1])
        res.update(end=now())
        purge(out)
        save(out/'result.json',res)
        snapshot(out)
        print(now(),tag,mode,res['status'],res.get('error',''),flush=True)
    return res
if __name__=='__main__':
    mode=sys.argv[1];ok=True
    for tag in sys.argv[2:]:
        r=simulate(tag,mode,N/'fixtures'/tag)
        if r['status']=='FAIL':ok=False
    sys.exit(0 if ok else 1)
