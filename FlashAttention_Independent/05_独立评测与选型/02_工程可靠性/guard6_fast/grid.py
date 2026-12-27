"""Test a predeclared edge-race prediction under isolated changes to delay values/order and port form."""
from replay import TARGET
from case_tools import *
PLAIN="""`celldefine
module x2(input CI,CYINIT,input [3:0] DI,S,output [3:0] O,CO);
   wire c0 = CI | CYINIT;
   wire c1 = S[0] ? c0 : DI[0];
   wire c2 = S[1] ? c1 : DI[1];
   assign CO = {2'b00,c2,c1};
   assign O = {1'b0,c2,c1^S[1],c0^S[0]};
   specify
     (CI => O[0])=(53,53);
     (S[0] => O[0])=(60,60);
     (S[1] => O[1])=(57,57);
     (S[0] => O[1])=(95,95);
     (CI => O[1])=(90,90);
     (DI[0] => O[1])=(129,129);
     specparam PATHPULSE$=50;
   endspecify
endmodule
`endcelldefine"""
def fixture(plain=False,full=False,no_sdf=False):
    head=PLAIN if plain else ''
    if no_sdf:
        assert plain
        for old,new in [(53,90),(60,95),(57,95)]:head=head.replace(f'({old},{old})',f'({new},{new})')
    body="""integer a,b; reg tr;
always @(o) if(tr) $display("TRANS %0t %b",$time,o);
initial begin
   #150000; tr=0; cy=0; ci=0;di=1;s=3;
   #1000; tr=1; $display("CAL CI %0t",$time); ci=1; #1000;
   $display("CAL S0 %0t",$time); s[0]=0; #1000;
   $display("CAL S1 %0t",$time); s[1]=0; #1000; tr=0;
   for (a=1;a<=128;a=a+1)
   for (b=1;b<=128;b=b+1) begin
     ci=0; #600; s[1]=0; #600; s[0]=0; #600;
     if (o!==4'b0010) $display("INIT_BAD %0d %0d %b",a,b,o);
     tr=(a==1 && b==2); if(tr) $display("TEST %0t",$time);
     s[0]=1; #(a);s[1]=1; #(b);ci=1; #1000; tr=0;
     $display("DATA %0d %0d %b %b",a,b,o,co);
   end
   $display("MICRO_END");$finish;
end"""
    wire='' if full else 'wire [3:2] unused; wire [21:20] low; assign o={unused,low};'
    return compose(TARGET,body,model='x2' if plain else 'CARRY4',o='o' if full else '{unused,low}',di="{3'b0,di[0]}",s="{2'b0,s[1],s[0]}",extra=wire,cy="1'b0",head=head)
def sdf_text(plain,change):
    h,c=getcell(TARGET)
    if plain:c=c.replace('"CARRY4"','"x2"')
    if change=='reverse':
        lines=c.splitlines()
        indices=[i for i,s in enumerate(lines) if '(IOPATH' in s]
        arcs=[lines[i] for i in indices]; assert len(arcs)==6
        for i,s in zip(indices,arcs[::-1]):lines[i]=s
        c='\n'.join(lines)
    if change=='S110':c=c.replace('95.0:126.0:126.0','110.0:126.0:126.0')
    if change=='C78':c=c.replace('90.0:112.0:112.0','78.0:112.0:112.0')
    if change=='nonlast':c=c.replace('60.0:79.0:79.0','75.0:79.0:79.0')
    return h+'\n'+c+'\n)\n'
# name, expected S/CI class delays, predeclared prediction (only split O + three/four options)
TESTS=[('vendor_paired_ref',95,90),('vendor_paired_full',95,90),('vendor_ug900_ref',95,90),('vendor_two_ref',95,90),
       ('plain_paired_ref',95,90),('plain_paired_full',95,90),('plain_paired_noSDF',95,90),('vendor_paired_S110',110,90),
       ('vendor_paired_C78',95,78),('vendor_paired_nonlast',95,90),('vendor_paired_reverse',60,53)]
def run(out,chosen):
    out.mkdir()
    stamp(out,[Path(__file__),P/'observe.py',P/'case_tools.py',P/'replay.py',OLD/'recheck/timing/micro.py',MODELS/'post_time_fast.sdf'])
    rows=[]
    for name,S,C in TESTS:
        if chosen and name not in chosen:continue
        model,mode,change=name.split('_');plain=model=='plain'
        no_sdf=change=='noSDF'
        full=change=='full'
        v=fixture(plain,full,no_sdf)
        s=None if no_sdf else sdf_text(plain,change)
        x=tested(out,name,mode,v,s,not plain)
        points={(int(a),int(b)):(o,c) for _,a,b,o,c in [l.split() for l in x.splitlines() if l.startswith('DATA ')]}
        assert len(points)==16384
        wrong={k for k,(o,c) in points.items() if o!='0100'}
        unknown={k for k,(o,c) in points.items() if 'x' in o.lower() or 'z' in o.lower()}
        co_bad={k for k,(o,c) in points.items() if c!='0011'}
        expected={k for k in points if sum(k)<S-C and not full and mode!='two'}
        delta=wrong^expected
        lines=[l for l in x.splitlines() if l.startswith(('CAL ','TRANS ','TEST '))]
        prefix=[];t0=0
        for l in lines:
            w=l.split()
            if w[0]=='CAL':t0=int(w[-1])
            elif w[0]=='TRANS':prefix.append(int(w[1])-t0)
            else:break
        report=dict(case=name,cal=lines,delay=prefix,count=len(points),wrong=len(wrong),co_bad=len(co_bad),unknown=len(unknown),states=dict(Counter(o for o,c in points.values())),first_counterexamples=sorted(delta)[:10],disagreement=len(delta),init_bad=x.count('INIT_BAD'),first=points[1,2],prediction_limit_ps=S-C)
        dump(out/name/'result.json',report)
        print(report)
        rows.append([name,len(points),len(wrong),len(unknown),x.count('INIT_BAD'),len(co_bad),S-C,len(expected),len(delta),prefix,points[1,2][0],*[sum(1 for k in wrong if sum(k)==s) for s in [S-C-1,S-C,S-C+1]]])
    table(out/'summary.csv','case n wrong unknown init_bad co_bad limit predicted_wrong prediction_errors observed_delays_ps original1_2 at_limit_minus1 at_limit at_limit_plus1',rows)
if __name__=='__main__':run(P/sys.argv[1],sys.argv[2:])
