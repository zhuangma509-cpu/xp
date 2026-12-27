"""Assertions and artifacts for frozen test benches applied to a second design."""
from pathlib import Path
from hashlib import sha256
import gzip
import os, re, shlex, subprocess, sys
import shutil
from arithmetic import B, D2, COMMON, HERE, internal_check
sys.path.insert(1,str(B))
from check_bus import check_trace
from generate import mem

def command(folder,args,path,*,reject=False):
    cmd = list(map(str,args))
    with (folder/'commands.log').open('a') as f:
        print(shlex.join(cmd),file=f)
    log = folder/path
    with log.open('w') as f:
        p = subprocess.run(cmd,cwd=folder,stdout=f,stderr=subprocess.STDOUT,timeout=600)
    text = log.read_text(errors='replace')
    fail = p.returncode!=0 or re.search(r'(?i)\b(?:fatal|fail|error):',text)
    assert bool(fail)==reject,(cmd,log,text[-500:])
    return text

def roots(design):
    files = (design/'synth.f').read_text().splitlines()
    assert len(files)==9
    return [design/p for p in files]

def zipfile(p):
    raw = p.read_bytes()
    with p.with_suffix(p.suffix+'.gz').open('xb') as f:
        with gzip.GzipFile(filename='',mode='wb',fileobj=f,mtime=0,compresslevel=5) as comp:
            comp.write(raw)
    p.unlink()
    return sha256(raw).hexdigest()

def enhanced(dst,n,x,z,rows,full):
    dst.mkdir()
    design = D2 if n==2 else B
    tb = B/'tb'
    ids = [0,2,7,8,938,1078,1199,*range(1200,len(x))]
    if full and n==2:
        ids = list(range(len(x)))
    plan = [(i,0,512,1024,1536,0,0,0) for i in ids]
    if n==2:
        plan += [tuple(map(int,line.split())) for line in (B/'data/stress.txt').read_text().splitlines()]
        for cut in [79,80,81,113,114,147,148,149,179,180,181,216,222,349]:
            for phase in [0,1]:
                plan.extend([(1203,0,512,1024,1536,cut,phase,3),(1200,1024,1536,0,512,0,0,3)])
    (dst/'plan.txt').write_text(''.join(' '.join(map(str,row))+'\n' for row in plan))
    xraw = x.astype('>u2')
    yraw = z['out'].astype('>u2')
    for values,name in [(xraw,'qkv.mem'),(yraw,'expected.mem')]:
        a = [mem(v.tobytes()) for v in values]
        (dst/name).write_bytes(b''.join(a[i] for i,*_ in plan))
    command(dst,['iverilog','-g2012',*(['-DNARROW'] if n==2 else []),'-s','bench','-s','probe',
                 '-s','smprobe','-o','sim',*roots(design),tb/'simple_sram_8port.v',tb/'bench.sv',
                 tb/'probe.sv',HERE/'smprobe.sv'],'compile.log')
    text = command(dst,['vvp','-N','sim','+PLAN=plan.txt','+QKV=qkv.mem','+EXPECT=expected.mem',
                        f'+TOTAL={len(plan)}'],'sim.log')
    aborts = sum(bool(r[5]) for r in plan)
    done = len(plan)-aborts
    assert re.findall(r'^END .+$',text,re.M)==[f'END {done} {aborts}']
    assert 'RESET_ACCESS' not in text
    frames = [tuple(map(int,l.split()[1:])) for l in text.splitlines() if l.startswith('FRAME ')]
    buffers = [tuple(map(int,l.split()[1:])) for l in text.splitlines() if l.startswith('BUFFER ')]
    assert len(frames)==len(plan) and len(buffers)==done
    with (dst/'bus.log').open() as f,(dst/'actual.mem').open('rb') as actual:
        l = f.readline()
        retired = events = 0
        for e,(i,q,k,v,o,cut,phase,flags) in enumerate(plan):
            a,b,start,cycles,*stats,stop,stale = frames[e]
            assert (a,b,cycles,stop,stale)==(e,i,cut or 350,cut,0)
            if flags&4 and e and plan[e-1][-1]&4:
                assert frames[e-1][2]+350==start
            beats = []
            while l and int(l.split()[0])==e:
                _,t,reset,write,addr,data = l.split()
                assert int(reset)==0
                beats.append((int(t),int(write),int(addr,16),int(data,16)))
                l = f.readline()
            events += len(beats)
            check_trace(beats,xraw[i].tobytes(),yraw[i].tobytes(),(q,k,v,o),cut)
            if not cut:
                assert stats==[64,64,64,64,210,350]
                assert buffers[retired]==(e,64,7,57,21,21)
                assert bytes.fromhex(actual.read(2560).decode('ascii'))==yraw[i].tobytes()
                retired += 1
        assert not (l or actual.read(1))
    total = internal_check(dst/'internal.log',plan,z,n,rows)
    ports = [tuple(map(int,l.split())) for l in (dst/'ports.log').read_text().splitlines()]
    assert len(ports)==349
    for s,prior,g in zip(rows[1:],rows,ports,strict=False):
        fire = s.get('fire')
        launch = bool(fire and fire[-1]==0)
        finish = bool(fire and fire[-1]==(31 if fire[0]=='Q' else 7))
        go = s['t'] in ([80] if n==2 else [88,120,152,184])
        exp = (s['t'],int(bool(fire)),int('push' in s),s['returned'],int('pop' in s),int('sm' in s),
               int('take' in s),int('incoming' in s),int('write' in s),int(go),int(launch),int(finish),
               prior['reserved'],prior['filled'])
        assert g==exp,(s['t'],g,exp)
    # Preserve raw checks, move transient simulation files out of the evidence set.
    for name in ['sim','qkv.mem','expected.mem']:
        (dst/name).unlink()
    hashes = []
    for name in ['bus.log','actual.mem','internal.log']:
        hashes.append(zipfile(dst/name)+'  '+name)
    (dst/'raw.sha256').write_text('\n'.join(hashes)+'\n')
    return dict(lanes=n,plan_rows=len(plan),completed=done,aborts=aborts,stimuli=len(ids),
                output_words=512*done,bus_beats=events,internal_events=total,
                exp_codes=272*done,p_rows=32*done,alpha_codes=16*done,
                model_edges=len(ports),word_errors=0,internal_errors=0,protocol_errors=0)
