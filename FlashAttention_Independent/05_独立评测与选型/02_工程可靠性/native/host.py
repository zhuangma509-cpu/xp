"""Peak II=2048 host and standard sequential II=2048+C. One reset interrupted frame then four completions."""
from common_native import *
from check import rows,firstdiff
def prepare_shell(tag,out,info):
    core,kind,P=part(tag);c=CYC[core];peak=kind=='overlap'
    assert P==12000 and kind in SHELL
    qkv=[int(l[0],16) for l in rows(out/'input.mem')]
    y=[int(l[0],16) for l in rows(out/'expected.mem')]
    assert len(qkv)==7680 and len(y)==2048 and rows(out/'plan.txt')[1:]==[['0','0'],['147','0'],['2','0'],['569','127'],['1232','0']]
    script=[];launch=[];read=[];starts=[]
    def step(busy=0,done=0,*,rst=1,start=0,w=None,r=None):
        assert w is None or r is None
        en=int(w is not None or r is not None);we=int(w is not None)
        addr=0;data=0;expect=0
        if w is not None:addr=w%1536;data=qkv[w]
        if r is not None:addr=1536+r%512;expect=y[r];read.append(r)
        ready=en if peak else int(rst and not (start or busy))
        if start:starts.append(len(script))
        assert not en or ready
        want=(int(busy)<<18)|(int(done)<<17)|(ready<<16)|expect
        script.append(f'{rst} {int(start)} {en} {we} {addr:03x} {data:04x} {want:05x}\n')
    for _ in range(5):step()
    for j in range(1536):step(w=3*1536+j)
    for j in range(1,128):step(j>1,start=j==1)
    for j in range(9):step(j==0,rst=0)
    for _ in range(5):step()
    prefix=513-c
    for f,ix in enumerate([0,1,2,4]):
        for j in range(1536):step(w=ix*1536+j)
        launch.append(len(script))
        for j in range(1,c+1):
            r=None
            if peak:
                if j==c:r=f*512
                elif f:r=(f-1)*512+prefix+j-1
            step(j>1,start=j==1,r=r)
        for j in range(int(peak),prefix if peak and f<3 else 512):step(done=j==int(peak),r=f*512+j)
    for _ in range(2):step()
    assert read==list(range(2048)) and len(starts)==5
    ii=2048 if peak else 2048+c
    assert [x-launch[0] for x in launch]==[i*ii for i in range(4)]
    (out/'host.mem').write_text(''.join(script))
    (out/'host.svh').write_text(f'localparam integer N={len(script)}, PERIOD={P};\n')
    shutil.copyfile(N/'host.sv',out/'bench.sv')
    save(out/'host.json',dict(order=[569,0,147,2,1232],cut=[127,0,0,0,0],ticks=len(script),launch_ticks=starts,II=ii,traffic='peak' if peak else 'sequential'))
def assess_shell(tag,mode,base,out,sim,result,check):
    core,kind,P=part(tag)
    info=read(base/'host.json');n=info['ticks']
    check(sim.count(f'FINISHED completed=4 aborted=1 ticks={n} writes=7680 reads=2048')==1 and sim.count('FINISHED')==1,'incomplete')
    for label,count in [('START',5),('BUSY_RISE',5),('DONE_RISE',4)]:
        check(len(re.findall('^'+label+' ',sim,re.M))==count,label+' count')
    a=rows(out/'output.mem');b=rows(base/'expected.mem')
    result.update(words=len(a),expected_words=len(b),first_word_difference=firstdiff(a,b),host=info)
    check(a==b and len(b)==2048,'readback or count')
    if a==b:result.update(output_sha256=hashlib.sha256(bytes.fromhex(''.join(q[0] for q in a))).hexdigest())
    obs=rows(out/'samples.txt');script=rows(base/'host.mem')
    ref=rows(base/'rtl/samples.txt') if mode!='rtl' else obs
    result.update(boundaries=len(obs),expected_boundaries=n*2)
    check(len(script)==n and len(obs)==len(ref)==n*2,'sample count')
    for j,q in enumerate(obs):
        i=j//2;e=168000+P//2+P*(22+i)
        v=int(script[i][6],16)
        want=['be'[j%2],str(e if j%2 else e-2000),*script[i][:6],*list(f'{v>>16:03b}'),f'{v&65535:04x}']
        if q!=want or j>=len(ref) or ref[j]!=q:
            if 'first_difference' not in result:
                result.update(first_difference=dict(index=j,ps=int(q[1]),edge_ps=e,actual_BE=obs[i*2:i*2+2],rtl_BE=ref[i*2:i*2+2],expected=want))
            check(False,'host B/E expected or RTL difference')
