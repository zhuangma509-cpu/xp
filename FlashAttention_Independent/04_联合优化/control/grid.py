from assemble import make
from ooc import P
import traceback,sys
def cases():
    for m in ['kv','kv,fold','shared','xor','flat','shared,xor,flat']:
        yield 'ram_'+m.replace(',','_'),dict(mem=m)
    for k,st in [('nr8',8),('nr4',4)]:yield k,dict(mem='nr',stages=st)
    yield 'pair',dict(layout='pair')
    yield 'half',dict(layout='half')
    yield 'ce',dict(phys='c')
    yield 'vdic',dict(phys='vdic')
    yield 'recip',dict(stages='recip')
    yield 'recip321',dict(stages='recip',arch='qps',layout='pair',phys='vdic')
    for n,mode,stages,op,mem,layout in [
      ('exact325','base2',8,'qps','shared,xor,flat,nr','pair'),
      ('exact321','base2',4,'qps','shared,xor,flat,nr','pair'),
      ('small','wide',6,'qps','shared,xor,flat,nr','normal'),
      ('small4','wide',4,'qps','shared,xor,flat,nr','normal'),
      ('eco4','wide',4,'qps','shared,xor,flat,nr','pair'),
      ('eco6','wide',6,'qps','shared,xor,flat,nr','pair'),
      ('ecoPlain','wide',8,'qpsl','shared,xor,flat','pair'),
      ('ecoSplit','wide',8,'qps','kv,fold,xor,flat,nr','pair'),
      ('ecoCtrl','wide',8,'qps','nr','pair'),
      ('curve','curve10_u10',8,'qps','shared,xor,flat,nr','pair'),
      ('tiny','curve10_u10',6,'qps','shared,xor,flat,nr','normal'),
      ('base8','base2',8,'qps','shared,xor,flat,nr','normal')]:
        yield n,dict(lanes=2,mode=mode,phys='vdic',stages=stages,arch=op,mem=mem,layout=layout)
    for st in [8,16]:
        for op in ['','q','p','qp']:
            yield f'fact{st}{op}',dict(stages=st,arch=op)
if __name__=='__main__':
    for n,kw in cases():
        if sys.argv[1:] and n not in sys.argv[1:]:continue
        if (P/'results'/n).exists():continue
        try:make(n,**kw)
        except Exception:
            print('ERROR',n,flush=True);traceback.print_exc()
