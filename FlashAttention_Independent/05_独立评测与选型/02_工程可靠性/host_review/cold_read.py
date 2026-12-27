"""Intentional protocol misuse. Replay the historic O0 request before first QKV load."""
from run import *
if not __debug__:raise RuntimeError('assertions required')
dest=HERE/sys.argv[1]
dest.mkdir()
rows=[]
for core in ('guard307','guard6'):
    for kind in ('orig','overlap'):
        f=Frozen(core+'_'+kind+'_12')
        w=dest/f.tag;w.mkdir()
        hist=next(x for x in f.frozen_requests if x[:5]==['1','0','1','0','600'])
        (w/'requests.txt').write_text('1\n'+' '.join(hist[:6])+'\n')
        commands=[['iverilog','-g2012','-DRTL','-DEXP=1']+(['-DSTREAM_VIEW'] if f.stream else [])+
            ['-s','observe','-o','sim']+list(map(str,f.sources))+[str(HERE/'capture.sv')],['vvp','-N','sim']]
        records=[]
        for name,cmd in zip(('compile.log','simulate.log'),commands):
            with (w/name).open('xb') as fd:
                ret=subprocess.run(cmd,cwd=w,stdout=fd,stderr=subprocess.STDOUT,timeout=60,env={**os.environ,'TMPDIR':str(w)})
            records.append(dict(argv=cmd,exit=ret.returncode))
            put(w/'commands.json',records)
        (w/'sim').unlink()
        f.recheck()
        assert records[0]['exit']==0 and not (w/'compile.log').read_bytes()
        trace=(w/'capture.txt').read_text().split()
        diagnostic=(w/'simulate.log').read_text()
        assert trace[:5]==['0','436000','1010','600','0000'] and trace[9]=='438000'
        if f.stream:
            assert trace[5]==trace[10]=='00000' and ret.returncode==0 and 'OBSERVED ticks=1' in diagnostic
        else:
            assert trace[5]==trace[10]=='1xxxx' and ret.returncode!=0 and 'FATAL' in diagnostic and 'unknown tick=' in diagnostic
        rows.append(dict(point=f.tag,request=1536,B=trace[5],E=trace[10],sim_exit=ret.returncode,
                   result='no_grant' if f.stream else 'UNINITIALIZED_READ_X'))
        print(rows[-1])
csvfile(dest/'cold_read.csv',rows)
