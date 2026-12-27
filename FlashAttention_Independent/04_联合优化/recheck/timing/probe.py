"""Only hierarchical reads. No assignment, force, clocking block, or changed test stimulus."""
import gate_guard as g, xrun, fcntl, time, sys, shutil, json, datetime
from pathlib import Path
P=Path(__file__).resolve().parent
t0=g.timed
def timed(out,step,cmd):
    if step!='elaborate': return t0(out,step,cmd)
    with (P/'xelab.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        while shutil.disk_usage(P).free<1550*1024**2 or int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])<8*1024**2:
            print('WAIT',datetime.datetime.now(),flush=True)
            time.sleep(15)
        print('ELAB',datetime.datetime.now(),flush=True)
        try: return t0(out,step,cmd)
        finally: print('END ELAB',datetime.datetime.now(),flush=True)
ref=g.reference
def probe(out,info):
    ref(out,info)
    base=xrun.HERE/'paired_monitor'
    bench=(base/'bench.sv').read_text()
    assert bench.startswith((out/'bench.sv').read_text().split('endmodule')[0])
    for n in ('sample.svh','input.mem','plan.txt','expected.mem','expected_bus.txt'):
        assert (base/n).read_bytes()==(out/n).read_bytes(),n
    pins={}
    c='CI CYINIT DI S O CO'
    for tag,suf in [('last','4'),('prev','5')]:
        n=f'step[13].sampled.bb_reg[{suf}]_srl2_i_'
        for i,kind in enumerate(['I0 O',c,'I0 I1 O','I0 I1 I2 O'],1):
            pins[tag+str(i)]=[n+str(i),kind]
    for i in [1,2,5,6]:
        pins['up'+str(i)]=['step[10].sampled.rr_reg[21]_i_'+str(i),c]
    for i in [1,2,7]:
        pins['low'+str(i)]=['step[10].sampled.rr_reg[19]_i_'+str(i),c]
    for i in range(22):
        pins['ff'+str(i)]=[f'step[10].sampled.rr_reg[{i}]','C CE R D Q']
    pins['srl']=['step[13].sampled.bb_reg[4]_srl2','CLK CE D Q']
    name_map={'r8':'step[8].next_r','r9':'step[9].next_r','d7':'step[7].sampled.dd','r7':'step[7].sampled.rr'}
    (out/'pins.json').write_text(json.dumps(dict(pins=pins,wires=name_map),indent=1))
    lines=['`ifndef RTL','integer evfd; initial evfd=$fopen("events.txt","w");']
    net=(Path(info['model_dir'])/'post_time.v').read_text()
    for lane in range(4):
        p=f'dut.core.\\math[{lane}].unit .'
        bundle={tag:','.join(p+'\\'+n+' .'+k for k in kinds.split()) for tag,(n,kinds) in pins.items()}
        bundle.update({tag:p+'\\'+n+' ' for tag,n in name_map.items()})
        for n,kinds in pins.values():
            assert net.count('\\'+n+' \n       (')>=4,n
        for tag,params in bundle.items():
            fmt=' %b'*(1+params.count(','))
            extra=f'$fdisplay(evfd,"%0t {lane} {tag}{fmt}",$time,{params});'
            lines.append(f'always @({params}) if($time>=2800000 && $time<=5070000) '+extra)
            lines.append(f'always @(posedge clk) if($time>=2800000 && $time<=5070000) '+extra.replace(f'{lane} {tag}',f'{lane} @{tag}'))
    lines.append('`endif')
    (out/'bench.sv').write_text(bench.replace('endmodule','\n'.join(lines)+'\nendmodule'))
    xrun.stamp(out,[Path(__file__),xrun.HERE/'gate_guard.py',base/'bench.sv',out/'pins.json',out/'bench.sv'])
    ref_hash=(out/'inputs.sha256').read_text()
    (out/'probe.sha256').write_text(ref_hash)
if __name__=='__main__':
    g.timed=timed
    if '--probe' in sys.argv:
        sys.argv.remove('--probe')
        g.reference=probe
    g.main()
