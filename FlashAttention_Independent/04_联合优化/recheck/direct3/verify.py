"""Postcheck every sample, source and command for the three unmodified tops."""
from run import R,U,T,sha,digest,manifest,sources,evidence,SPECS
import json,sys,re,gzip
def main():
    assert __debug__
    d=R/sys.argv[1]
    x,y,info=evidence()
    src=json.loads((d/'source.json').read_text())
    for key in info:
        if key!='versions':assert info[key]==src[key]
    correct=y.astype('>u2').tobytes()
    refs=list(info['checks'])+[f'results/{k}/teacher/actual.u16be' for k in ['eq','eq4','eq6','guard','guard4']]+[f'recheck/split/{k}/teacher/actual.u16be' for k in ['fast','guard']]+['recheck/impl/g309/guard309/teacher/actual.u16be']
    for p in refs:
        assert (U/p).read_bytes()==correct
        print('REF',p,sha(U/p))
    for k,c in SPECS.items():
        rec=json.loads((d/(k+'.json')).read_text())
        assert rec['cycles']==c and rec['frames']==len(x)==1233 and rec['words']==y.size==631296
        assert rec['nine']==manifest(k)['nine'] and rec['sources']==manifest(k)['sources']
        assert rec['default']==1 and not rec['watcher'] and not rec['override'] and rec['mode']=='wide_eq'
        assert (d/f'{k}.compile').read_text().splitlines()==[
            ' '.join(map(str,['iverilog','-g2012','-s','tb_flash_attention','-o',k+'.vvp',*sources(k),T/'rtl/simple_sram_8port.v',T/'tb/tb_flash_attention.v'])),
            f'vvp -N ../{k}.vvp']
        raw=(d/f'{k}.u16be').read_bytes()
        assert raw==correct and rec['actual']==digest(raw)
        log=gzip.decompress((d/f'{k}.log.gz').read_bytes()).decode()
        assert not re.search(r'FAIL|FATAL|WARNING|ERROR',log,re.I)
        chunks=log.split('ID ')
        assert len(chunks)==1234 and chunks[0]==''
        for i,t in enumerate(chunks[1:]):
            assert t.startswith(f'{i} SHA {digest(raw[i*1024:(i+1)*1024])}\n')
            assert t.count(f'PASS: all 512 output words match golden ({c} compute cycles)')==1
        print(f'PASS {k} cycles={c} frames=1233 words=631296 mismatch=0 refs={len(refs)} output={rec["actual"]} rtl={rec["nine"]}')
if __name__=='__main__': main()
