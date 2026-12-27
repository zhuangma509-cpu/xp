"""Cut the residual down to one CARRY4 with one unrelated LUT6. Test grouping, history and timing offsets."""
import sibling as base
from sibling import *
orig=base.sibling
def reduced(tr,h,port='original',mini=False,absent=False,watch=False,**opts):
    v,sdf,keep=orig(tr,h,upstream=False,load='none',active=(() if absent else (58,)),**opts) if not absent else direct(tr,h,opts)
    old='unit core (.addr(p));'
    if mini:
        assert not absent
        v=v.replace('unit(output [87:0] addr);','unit(output [4:0] addr);')
        v=v.replace('.O(addr[14:11])','.O(addr[3:0])').replace('.O(addr[58])','.O(addr[4])')
        if port=='original':
            v=v.replace(old,'wire [3:0] main; wire other; unit core (.addr({other,main}));')
        elif port=='each':
            v=v.replace(old,'wire a,b,c,d,e; unit core (.addr({a,b,c,d,e}));')
        elif port=='flat':v=v.replace(old,'wire [4:0] main;unit core (.addr(main));')
        else:raise ValueError(port)
    elif port=='original':
        ver=(tr/'cone.v').read_text().split('module flash_attention_top')[-1]
        expr=re.search(r'online core\s+\(\.addr\((\{[^\)]*\})\)',ver)[1]
        names=set(x.split('[')[0] for x in expr[1:-1].split(','))
        declarations=[re.search(r'wire (?:\[\d+:\d+\])?'+x+';',ver)[0] for x in sorted(names)]
        declarations+=['unit core (.addr('+expr+'));']
        v=v.replace(old,'\n'.join(declarations))
    elif port=='two':
        v=v.replace(old,'wire [72:0] high; wire [14:0] low; unit core (.addr({high,low}));')
    elif port=='three':
        v=v.replace(old,'wire [72:0] high; wire [3:0] low; wire [10:0] unused;unit core (.addr({high,low,unused}));')
    elif port=='flat':pass
    else:raise ValueError(port)
    if watch:v=v.replace('endmodule','always @(core.addr) if ($time>=594000) $display("BUS %0t %b",$time,core.addr);\nendmodule',1)
    return v,sdf,keep
def direct(tr,h,opts):
    v,s,kp,ext=build(tr,h,upstream=False,load='none',**opts)
    return v,s,kp
base.sibling=reduced
def variants():
    shortwin=dict(arm=594000)
    five=dict(arm=594000,mini=True)
    return [('record',{}),('window',shortwin),('no58',dict(shortwin,absent=True)),('spare58',dict(shortwin,split=True)),
            ('flat',dict(shortwin,port='flat')),('two',dict(shortwin,port='two')),('three',dict(shortwin,port='three')),
            ('observe',dict(shortwin,watch=True)),('late',dict(shortwin,offset=75)),('shift',dict(shortwin,offset=11)),
            ('five',five),('five_each',dict(five,port='each')),('five_flat',dict(five,port='flat')),
            ('five_spare',dict(five,split=True)),('five_shift',dict(five,offset=11)),('five_late',dict(five,offset=75))]
if __name__=='__main__':invoke(A/sys.argv[1],A/sys.argv[2],variants())
