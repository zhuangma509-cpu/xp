# Address generator mathematical check. Includes nominal beats past first abort.
from itertools import product
n=0
for base,blk,v in product(range(2048),range(2),range(2)):
 addr=[base+256*blk+(i if v else i*32) for i in range(8)]
 for beat in range(32):
  ref=[base+256*blk+(8*beat+i if v else beat+32*i) for i in range(8)]
  assert addr==ref and max(addr)<4096
  assert (addr[7]>=2048)==any(x>=2048 for x in ref)
  addr=[x+(8 if v else 1) for x in addr];n+=1
print('Address model OK:',n,'beats,',n*8,'lane addresses')
# Check the head update for every legal occupancy, rd pointer and push/pop transition.
n=0
for size,rd,push,pop in product(range(17),range(16),range(2),range(2)):
 if (size==0 and pop) or (size==16 and push):continue
 items=[(rd+i)%16 for i in range(size)]
 head=rd if size else None
 if pop and size>1:head=(rd+1)%16
 elif push and (size==0 or (size==1 and pop)):head='new'
 after=items[pop:]+['new']*push
 if after:assert head==after[0]
 n+=1
print('FIFO head model OK:',n,'transitions')
