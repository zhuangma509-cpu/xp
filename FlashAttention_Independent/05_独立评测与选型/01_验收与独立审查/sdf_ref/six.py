"""Six original CELLs, first read slow MAX. No complete core or editing of source logs."""
import os,sys,shlex,json,re,hashlib,subprocess,shutil,time
from pathlib import Path
from collections import defaultdict
A=Path(__file__).resolve().parent
B=A/sys.argv[1]
W=A.parents[1]/'02_工程可靠性/address/onset/11500'
T=W/'trace'
def read(p):return p.read_text()
def dump(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def ver(s):return chr(92)+s.split('/')[-1]+' '
graph=json.loads(read(T/'pins.json'))
target='core/addr[87]_INST_0_i_4'
pins=['DI[0]','S[1]','S[2]','S[0]','CI']
sources=[graph[target]['inputs'][p] for p in pins]
cells=[p.rsplit('/',1)[0] for p in sources]
raw=read(T/'post_time.sdf')
parts=raw.split('(CELL \n')
blocks=[q for q in parts[1:-1] if re.search(r'\(INSTANCE (.+)\)',q)[1].replace(chr(92),'') in cells+[target]]
links=[q for q in parts[-1].splitlines() if 'INTERCONNECT ' in q and q.split()[2].replace(chr(92),'').startswith(target+'/')]
assert len(blocks)==6 and len(links)==5
def annot(transfer,open_tail=False):
    out=parts[0]+''.join('(CELL \n'+q for q in blocks)+'(CELL \n'+parts[-1].split('(INTERCONNECT ')[0].rstrip()+'\n'
    for row in links:
        key=row.split()[2].rsplit('/',1)[-1]
        if key in transfer:
            row=re.sub(r'(\d+\.\d+)',lambda m:f'{float(m[1])+transfer[key]:.1f}',row)
        out+=row+'\n'
    return out+')\n'+('' if open_tail else ')))\n')
def bench(probe):
    h=chr(96)+'timescale 1ps/1ps\n'+"""module check_course; flash_attention_top dut(); endmodule
module flash_attention_top; sampled core(); endmodule
module sampled;
wire [10:8] addr2;
wire [10:4] addr114_out;
wire blank,ci,s0;
wire [3:0] skip;
wire [2:0] spare;
"""
    o=['addr2[8]','addr2[9]','addr2[10]','s0','ci']
    net=read(T/'cone.v')
    stim={}
    for k,name in enumerate(cells):
        kind=graph[name]['kind']
        if kind.startswith('LUT'):
            width=int(kind[-1])
            tag='x%d'%k
            init=re.search(r'\.INIT\((\d+\'h[A-Fa-f0-9]+)\)\)\s+'+re.escape(ver(name)),net)[1]
            h+=f'reg [{width-1}:0] {tag};\n'
            h+=kind+' #(.INIT('+init+')) '+ver(name)+'('+','.join(f'.I{i}({tag}[{i}])' for i in range(width))+',.O('+o[k]+'));\n'
            for i in range(width):stim[name+'/I'+str(i)]=f'{tag}[{i}]'
        else:
            assert kind=='CARRY4'
            h+='reg [3:0] d,s; reg c;\n'
            h+='CARRY4 '+ver(name)+"(.CI(c),.CO({ci,spare}),.CYINIT(1'b0),.DI(d),.O(addr114_out[7:4]),.S({s[3],s[2],s[1],s[0]}));\n"
            stim[name+'/CI']='c'
            for i in range(4):
                stim[name+f'/DI[{i}]']=f'd[{i}]'
                stim[name+f'/S[{i}]']=f's[{i}]'
    h+='CARRY4 '+ver(target)+"(.CI(ci),.CO(skip),.CYINIT(1'b0),.DI({1'b0,1'b0,1'b0,addr2[8]}),.O({blank,addr114_out[10:8]}),.S({1'b0,addr2[10:9],s0}));\n"
    for k,pin in enumerate(pins):
        if probe:
            key=ver(target)+'.'+pin
            h+=f'always @({o[k]}) $display("SRC {k} %0t %b",$time,{o[k]});\n'
            h+=f'always @({key}) $display("DST {k} %0t %b",$time,{key});\n'
    h+='wire [3:0] y={blank,addr114_out[10:8]};\nalways @(y) $display("OUT %0t %b",$time,y);\ninitial begin\n'
    t=0;seen=set();events=[]
    with (W/'slow_max/BASE/events.txt').open() as f:
        for l in f:
            _,stamp,pin,val=l.split();stamp=int(stamp)
            if stamp>495750:break
            if pin not in stim:continue
            seen.add(pin)
            if stamp==0 and val=='x':continue
            if stamp>t:h+='#%d; '%(stamp-t)
            t=stamp
            h+=stim[pin]+"=1'b"+val+';\n'
            events.append((stamp,pin,val))
    assert seen==set(stim)
    h+='#%d; $display("READ %%0t %%b",$time,y); $finish; end\nendmodule\n'%(495750-t)
    return h,events
def run(name,v,s):
    d=B/name;d.mkdir()
    (d/'bench.v').write_text(v);(d/'slice.sdf').write_text(s)
    glbl=str(Path(os.environ['VIVADO_BIN']).parent/'data/verilog/src/glbl.v')
    cmds=[['xvlog','bench.v',glbl],['xelab','work.check_course','work.glbl','-L','simprims_ver','-L','unimacro_ver','-L','secureip','-sdfmax',f'/check_course/dut={d}/slice.sdf','-transport_int_delays','-pulse_int_r','0','-pulse_r','0','-s','test','-mt','2'],['xsim','test','-runall']]
    for cmd in cmds:
        with open(d/'commands.txt','a') as c,open(d/(cmd[0]+'.stdout'),'w') as out:
            print(shlex.join(cmd),file=c,flush=True)
            p=subprocess.run(cmd,cwd=d,timeout=75,stdout=out,stderr=subprocess.STDOUT)
            print('exit',p.returncode,file=c)
            assert p.returncode==0
    sim=read(d/'xsim.stdout');elog=read(d/'xelab.stdout')
    assert elog.count('43-3452')==1 and elog.count('WARNING:')==elog.count('43-3431')
    assert 'SW Build 6299465' in sim and 'Time resolution is 1 ps' in sim
    assert 'Fatal' not in sim and 'WARNING:' not in sim
    def changes(tag):return [(int(i),int(t),v) for i,t,v in re.findall('^'+tag+r' (\d+) (\d+) (\w+)$',sim,re.M)]
    src=changes('SRC');dst=changes('DST')
    final=re.findall(r'^READ 495750 (\w+)$',sim,re.M)
    assert len(final)==1
    out=re.findall(r'^OUT (\d+) (\w+)$',sim,re.M)
    shutil.rmtree(d/'xsim.dir')
    return dict(case=name,source=src,destination=dst,output=out,read=final[0])
tests=[('original',{},True,False)]+[(f'one_{i}',{p:1000},True,False) for i,p in enumerate(pins)]
tests += [('allbits',dict.fromkeys(pins[:-1],1000),True,False),('open',{},True,True),('no_taps',{},False,False),
        ('no_taps_add',dict.fromkeys(pins[:-1],1000),False,False),('no_taps_ci',{'CI':1000},False,False)]
plan=[]
for name,change,probe,op in tests:
    v,edges=bench(probe);s=annot(change,op)
    plan.append((name,v,s))
dump(B/'frontier.json',edges)
dump(B/'plan.json',dict(pins=pins,hypothesis='source times 1531/1704/2131/2268/2290 ps. Input increments for S and DI will not change the output, while CI will. Original late read 00xx.',tests=tests,inputs=[(n,sha(v),sha(s)) for n,v,s in plan]))
print('plan',sha(read(B/'plan.json')))
result=[]
for n,v,s in plan:
    while int(re.search(r'MemAvailable:\s+(\d+)',read(Path('/proc/meminfo')))[1]) < 8*1024*1024:time.sleep(10)
    o=run(n,v,s)
    result.append(o);dump(B/'summary.json',result)
    print(n,o['destination'],o['output'][-3:],o['read'])
