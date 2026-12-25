"""Compare sample bus and internal events. Python 3.9+, pass V3 build/, test build/, cycles."""
import sys,csv
from pathlib import Path
from collections import Counter
def need(ok,*detail):
 if not ok: raise ValueError(detail)
def get(folder,n):
 p=Path(folder)
 with (p/'bus_trace.csv').open(encoding='utf-8-sig') as f: rows=list(csv.DictReader(f))
 need(len(rows)>=n,folder,'short trace')
 bus=[]; writes={}; cnt=Counter()
 for i,r in enumerate(rows,1):
  wr=int(r['wr_mode']); en=int(r['en'],16)
  need(wr in (0,1) and en in (0,255) and (en or not wr),folder,i,'mode/en')
  if i>n:
   need(not en,folder,i,'post done'); continue
  need(int(r['cycle'])==i,folder,i,'time')
  b=[wr,en]
  if en:
   a=[int(r['addr'+str(j)]) for j in range(8)]
   need(len(set(a))==8 and min(a)>=0 and max(a)<2048 and len({x//512 for x in a})==1,folder,i,a)
   cnt[a[0]//512]+=1
   need(wr==(a[0]>=1536),folder,i,'region')
   b+=a
   if wr:
    for j,adr in enumerate(a):
     val=int(r['w'+str(j)],16)
     need(adr not in writes and 0<=val<=65535,folder,i,'bad write')
     writes[adr]=val;b.append(val)
  bus.append(b)
 need(cnt=={0:64,1:128,2:128,3:64},folder,cnt)
 out=[int(x,16) for x in (p/'rtl_output.mem').read_text().split()]
 need(len(out)==512 and writes==dict(enumerate(out,1536)),folder,'output')
 events=[]
 for line in (p/'trace.txt').read_text().splitlines():
  if not line.strip():continue
  kind,t,*args=line.split()
  events.append((kind,int(t),*(int(x,16) for x in args)))
 need(len(events)==324,folder,'event count',len(events))
 return bus,events
if __name__=='__main__':
 _,a,b,n=sys.argv
 for label,left,right in zip(('bus','events'),get(a,int(n)),get(b,int(n))):
  for i,(x,y) in enumerate(zip(left,right),1):need(x==y,label,i,x,y)
  print('OK',label,len(left))
