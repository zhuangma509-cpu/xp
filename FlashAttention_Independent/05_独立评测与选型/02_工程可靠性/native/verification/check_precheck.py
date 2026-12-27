"""Separate, preliminary bare RTL harness rejections. Emit a CSV to stdout."""
import csv,sys
from collect import N,F,P,rows,read,rel,digest
w=csv.writer(sys.stdout,lineterminator='\n')
w.writerow(['point','precheck','cause','original_boundary_rows','frozen_boundary_rows','last_B_ps','paired_E_ps','prefix_equal','plan_input_bus_output_equal','source'])
for tag in P:
    if '_bare_' not in tag:continue
    q=N/'precheck'/tag/'rtl';d=F/tag/'rtl'
    c=read(q/'result.json')
    a=rows(q/'samples.txt');b=rows(d/'samples.txt')
    assert c['status']=='FAIL' and c['failures']==['partial boundary']
    assert a==b[:-1] and len(a)%2 and a[-1][0]=='b' and b[-1][0]=='e'
    assert a[-1][2:]==b[-1][2:] and a[-1][4:8]==['0','0','0','00']
    assert int(a[-1][1])+2000==int(b[-1][1])
    assert all(digest(q/f)==digest(d/f) for f in ['plan.txt','input.mem','output.mem','bus.txt'])
    w.writerow([tag,c['status'],c['failures'][0],len(a),len(b),a[-1][1],b[-1][1],True,True,rel(q/'result.json')])
