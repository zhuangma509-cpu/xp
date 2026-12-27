"""Row-wide coefficient storage and four independent exact correction lanes."""
from pathlib import Path
HERE=Path(__file__).parent

def install(s, once):
    piped='wire [20:0] dcommit=' in s
    feed='d_pending,dtag,dcommit' if piped else 'sv && sk,{sq,sr},dval'
    s=once(s,' // Two banks indexed by group', ''' // Single shared denominator service. The store is 16 x 20 bits,
 // one write each time a row is ready and one read per half packet.
 wire coef_write;
 wire [3:0] coef_row;
 wire [19:0] coef_payload;
 reg [19:0] coeffs[0:15];
 reg [19:0] coef1,coef2;
 row_recip make_coeff(clk,run,'''+feed+''',coef_write,coef_row,coef_payload);
 always @(posedge clk) if(run && coef_write) coeffs[coef_row]<=coef_payload;
 // Two banks indexed by group''')
    s=once(s, '.u(u),.d(d2),.y(norm', '.u(u),.d(d2),.coeff(coef2),.y(norm')
    s=once(s, 'd2<=d1;', 'd2<=d1;\n     coef1<=coeffs[r]; coef2<=coef1;')
    s=once(s,' // Two merge stages', '''`ifndef SYNTHESIS
 reg [15:0] have_coef;
 always @(posedge clk) begin
    if(!run) have_coef<=0;
    else begin
       if(coef_write) begin
           if(have_coef[coef_row]) $fatal(1,"coefficient already stored");
           have_coef[coef_row]<=1;
       end
       if(take && have_coef[r]!==1'b1) $fatal(1,"coefficient not ready");
    end
 end
`endif
 // Two merge stages''')
    return s, (HERE/'reciprocal.sv').read_text()
