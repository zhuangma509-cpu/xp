"""Time-division multiplex two partial sum banks onto a single 1R1W distributed memory.
Fixed dense, always granted, full precision, four output lanes per cycle.
"""
def install(s,one):
    assert 'pv_quant' not in s and 'pv_match' not in s and 'wire [5:0] pv_owner' not in s
    s=one(s,'reg [295:0] first[0:DEPTH-1],second[0:DEPTH-1];', '''// The first read supplies the old term for multiplication, the second
 // supplies the new term one cycle later to the rounding adder.
 reg [295:0] partials[0:2*DEPTH-1];''')
    s=one(s,'if(tag[2]) begin second[put]<=result;', '''partials[{tag[2],put}]<=result;
       if(tag[2]) begin''')
    s=one(s,'else begin first[put]<=result;','else begin')
    start=s.index(' for(j=0;j<LANES;j=j+1) begin:math')
    end=s.index(' integer kpipe;',start)
    s=s[:start]+""" wire [4:0] read_idx={part[0],slot};
 wire [295:0] storage_data=partials[read_idx];
 reg add_high;
 always @(posedge clk) if(ce) add_high<=part[0];
`ifndef SYNTHESIS
 always @(posedge clk) if(run && take) begin
   if(pop && tag[4] && keep && read_idx=={tag[2],put}) $fatal(1,"partial RAM collision");
   if(part==1 && !live[0]) $fatal(1,"unexpected bubble");
   if(missing0 || missing1 || bypass) $fatal(1,"dense mode only");
 end
`endif
 for(j=0;j<LANES;j=j+1) begin:math
   reg [50:0] scaled;
   reg [34:0] u;
   reg [33:0] high0,high1;
   wire [33:0] low=storage_data[37*j+:34];
   wire [33:0] high=storage_data[37*(j+4)+:34];
   wire [33:0] old_term=part[0] ? high0 : low;
   wire [33:0] new_term=add_high ? high1 : low;
   satdiv unit(.clk(clk),.ce(ce),.u(u),.d(d2),.y(norm[16*j+:16]));
   assign merged[35*j+:35]=u;
   always @(posedge clk) if(ce) begin
     if(!part[0]) high0<=high;
     if(part[0]) high1<=high;
     scaled<=old_term*alpha[r];
     u<={1'b0,new_term}+scaled[50:15]+(scaled[14] && (scaled[15] || |scaled[13:0]));
   end
 end
"""+s[end:]
    return s
