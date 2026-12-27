"""Observe simulated FF D and CARRY outputs on early and late clocks in a diagnostic netlist slice."""
import argparse,re,json,sys,shutil,csv
from pathlib import Path
from xrun import stamp,run,trim,HERE,LIBS,SRC,TRANSPORT,EXTRA
from payload_slice import REF,check
def prepare(src,out,factor,probe,style):
    out.mkdir(parents=True)
    files=[Path(__file__),HERE/'payload_slice.py',src/'test.sv',src/'pins.json',REF/'inside.txt',SRC/'glbl.v']
    for f in ['slice.v','post_time.sdf']:
        shutil.copyfile(src/f,out/f)
        files.extend([out/f,src/f])
    src_text=(src/'test.sv').read_text()
    if factor!=1:
        src_text=re.sub(r'#(\d+);?',lambda m:m[0].replace(m[1],str(int(m[1])*factor)),src_text)
        src_text=src_text.replace('forever #7000 ','forever #'+str(7000*factor)+' ')
        src_text=re.sub(r'\$time([<>]=?)(\d+)',lambda m:'$time'+m[1]+str(int(m[2])*factor),src_text)
        src_text=src_text.replace('$fdisplay(f,"%0t'+' %h'*9+'",$time,','$fdisplay(f,"%0t'+' %h'*9+'",$time/'+str(factor)+',')
        assert '$time/'+str(factor) in src_text
    if style=='nopulse':
        raw=(out/'post_time.sdf').read_text()
        assert '(PATHPULSE (50.0))' in raw
        (out/'post_time.sdf').write_text(raw.replace('(PATHPULSE (50.0))',''))
    if probe:
        net=json.loads((src/'pins.json').read_text())
        body=['integer sig; initial sig=$fopen("local.txt","w");']
        low=3100000*factor
        high=5020000*factor
        n=0
        for c,spec in net.items():
            if not '.unit/step[' in c:continue
            kind=spec['kind']
            if kind=='CARRY4': labels=['CI','CYINIT','DI','S','CO','O']
            elif kind=='FDRE' and 'sampled.rr_reg[' in c: labels=['D','Q']
            else: continue
            name='dut.core.'+'.'.join('\\'+p+' ' for p in c.split('/')[1:])+'.'
            params=','.join(name+p for p in labels)
            label=c.rsplit('/',1)[1]
            body.append(f'always @({params}) if($time>={low} && $time<{high}) $fdisplay(sig,"%0t {label}'+
                        ' %b'*len(labels)+f'",$time,{params});')
            n+=1
        print('trace groups',n,flush=True)
        src_text=src_text.replace('endmodule','\n'.join(body)+'\nendmodule')
    (out/'test.sv').write_text(src_text)
    stamp(out,[*files,out/'test.sv'])
def simulate(src,out,style):
    run(out,'net_compile',['xvlog',out/'slice.v',SRC/'glbl.v'])
    run(out,'compile',['xvlog','--sv',out/'test.sv'])
    switches=[*TRANSPORT]
    if style!='base': switches+=EXTRA+['-pulse_e','0']
    x=run(out,'elaborate',['/usr/bin/time','-v','-o','elab.usage','xelab','work.check_course','work.glbl',
           *LIBS,'-sdfmax','/check_course/dut='+str(out/'post_time.sdf'),*switches,'-s','test','-mt','2'])
    assert x.count('SDF backannotation was successful')==1
    sim=run(out,'simulate',['/usr/bin/time','-v','-o','run.usage','xsim','test','-runall'])
    assert 'END_UNIT' in sim and 'Fatal:' not in sim
    print('timing warnings',sim.count('Timing violation'),flush=True)
    trim(out)
    check(src.name,out)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('src',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--factor',type=int,default=1);p.add_argument('--probe',action='store_true')
    p.add_argument('--style',choices=('paired','base','nopulse'),default='paired')
    a=p.parse_args(); src=a.src.resolve();out=a.out.resolve()
    prepare(src,out,a.factor,a.probe,a.style);simulate(src,out,a.style)
