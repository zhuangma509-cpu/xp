"""Sweep the independently driven fifth bit while replaying the exact 12 ns residual stimulus."""
from rescope import *
sib='core/addr[58]_INST_0'
def run_case(top,out):
    out.mkdir();tr=top/'12000/trace';f=tr/'diag.sdf'
    head,cells=records(f.read_text());outcomes={}
    code=['`timescale 1ps/1ps','module check_course; flash_attention_top dut(); endmodule',
        'module flash_attention_top; reg [3:0] d,s;reg a,b;integer t,i;']
    blocks=[head]
    sites={'joined':{},'flat':{},'later_lut':{'lut':11},'later_s':{'s':17},'later_co':{'co':23},'earlier_lut':{'lut':-47}}
    for tag,opts in sites.items():
        if tag=='flat':code.append(f'wire [4:0] {tag}_z; slot {tag}(d,s,a,b,{tag}_z);')
        else:code.append(f'wire [3:0] {tag}_z;wire {tag}_a;slot {tag}(d,s,a,b,{{{tag}_a,{tag}_z}});')
        for name,n in [(k,'add'),(sib,'lut')]:
            body=re.sub(r'\(INSTANCE .*',f'(INSTANCE {tag}/{n})',cells[name])
            if 'lut' in opts and n=='lut':
                base=124+opts['lut'];body=body.replace(':124.0:124.0',f':{base}.0:{base}.0')
            if 's' in opts and n=='add':body=body.replace(':582.0:582.0',':599.0:599.0')
            if 'co' in opts and n=='add':body=body.replace(':526.0:526.0',':549.0:549.0')
            blocks.append(body)
    fmt=' '.join('%b' for _ in sites);args=','.join(name+'_z[3:0]' for name in sites)
    code+=['always @(joined_z,joined_a,flat_z) if(i<1) $display("OBS %0t %b %b %b %b %b",$time,d,s,joined_a,joined_z,flat_z[3:0]);',
           'initial begin for (i=0;i<=2401;i=i+1) begin',
           '  t=(i==0)?2614:(i+1399); d=7;s=7;a=0;b=1;',
           f'  #1200;$display("RESET %0d {fmt}",t,{args});',
           '  fork',
           '    begin #537;s[0]=0;#24;d[1]=0;#288;d[2]=0;#26;s[1]=0;#27;d[0]=0;#94;s[2]=0;#343;s[3]=1;#213;d[3]=1;end',
           '    begin #(t-1200);a=1;end',
           '    begin #2206;b=0; end',
           '  join',
           f'  #2500;$display("POINT %0d {fmt}",t,{args});',
           'end $display("CONE_END");$finish;end endmodule',
           'module slot(input [3:0] d,s,input a,b,output [4:0] z); wire c;wire [2:0] low;',
           "CARRY4 add(.CI(1'b0),.CYINIT(1'b0),.CO({c,low}),.DI({d[3],d[2],d[1],d[0]}),.S({s[3],s[2],s[1],s[0]}),.O(z[3:0]));",
           "LUT6 #(.INIT(64'h556AFFFF556A0000)) lut(.I0(b),.I1(1'b0),.I2(1'b0),.I3(1'b0),.I4(1'b0),.I5(a),.O(z[4]));",
           'endmodule']
    net=out/'pair.v';sdf=out/'pair.sdf'
    net.write_text('\n'.join(code)+'\n');sdf.write_text('\n(CELL '.join(blocks)+'\n)\n')
    write(out/'plan.json',dict(sites=sites,hypotheses=['Only joined fifth bit active during a finite event window can spoil this DI/S sequence.',
               'A control using the full output vector never settles to a wrong word.']))
    stamp(out,[Path(__file__),A/'lib_address.py',A/'rescope.py',net,sdf,f,SRC/'glbl.v',out/'plan.json'])
    elaborate(out,net,None,sdf,'max')
    sim=simulate(out);endcase(out)
    results={}
    for j,name in enumerate(sites,2):
        a=[(int(l.split()[1]),l.split()[j]) for l in sim.splitlines() if l.startswith('POINT ')]
        z=[(int(l.split()[1]),l.split()[j]) for l in sim.splitlines() if l.startswith('RESET ')]
        assert len(a)==len(z)==2402 and [n for n,v in a[1:]]==list(range(1400,3801))
        wrong=[n for n,v in a[1:] if v!='1000'];resets=[n for n,v in z if v!='0111']
        segments=[]
        for val,points in itertools.groupby(a[1:],key=lambda q:q[1]):
            pts=list(points);segments.append([pts[0][0],pts[-1][0],val])
        results[name]=dict(first=a[0],reset_diffs=resets,errors=len(wrong),windows=segments)
        log(name,'raw',a[0],'warm_reset_error',len(resets),len(wrong),segments[:10])
    write(out/'result.json',results)
if __name__=='__main__':run_case(A/sys.argv[1],A/sys.argv[2])
