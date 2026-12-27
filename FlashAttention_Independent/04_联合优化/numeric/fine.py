"""Generate four-stage fine (Q15) or wide (full-scale P, 17-bit A) arithmetic."""
from decimal import Decimal as D, localcontext
import math


def coefficients(gain, precision):
    # Generate by repeated multiplication, separate from model.py's pointwise exponentials.
    with localcontext() as ctx:
        ctx.prec = precision
        step = (-D(1)/16).exp()
        c = [round(D(16*gain)*step**i) for i in range(257)]
        corr = []
        for i in range(128):
            center = D(32*i) + D("15.5")
            fraction = (1 - step**(center/4096))/(1-step)
            corr.append(round(4096*fraction - center))
        corr[0] = corr[-1] = 0
        return c, corr


def lane(frozen, wide=False):
    gain = 65535 if wide else 32768
    c, k = coefficients(gain, 85)
    assert (c,k) == coefficients(gain, 145)
    slopes = [a-b for a,b in zip(c,c[1:])]
    assert c[0] == gain*16 and c[-1] == 0 and min(slopes) >= 0
    width = max(slopes).bit_length()
    assert width == 15 + wide
    phase = [r+k[r//32] for r in range(4096)]
    assert 0 <= min(k) <= max(k) < 64
    assert sorted(phase)==phase and phase[0]==0 and phase[-1]==4095
    seg = "\n".join(f"         8'd{i}: segment={{20'd{c[i]},{width}'d{delta}}};"
                    for i,delta in enumerate(slopes) if c[i])
    corrections = "\n".join(f"         7'd{i}: correction=6'd{v};" for i,v in enumerate(k))
    head = frozen.split(" end else begin: b2")[0]
    assert head.endswith("   end\n")
    return head.replace("No precision change.", f"E=1 selects scale {gain}.")+f""" end else begin: precise
   // C_j = round(16 * {gain} * exp(-j/16)), descent C_j - C_(j+1).
   function [{19+width}:0] segment(input [7:0] j);
     begin
       case(j)
{seg}
         default: segment={20+width}'d0;
       endcase
     end
   endfunction
   function [5:0] correction(input [6:0] i);
     begin
       case(i)
{corrections}
         default: correction=6'd0;
       endcase
     end
   endfunction
   reg [19:0] c1,c2,c3;
   reg [{width-1}:0] slope1,slope2;
   reg [11:0] raw1,f2;
   reg [5:0] k1;
   (* use_dsp = "no" *) reg [{width+11}:0] p3;
   // Subtract before testing the half-ULP bit. c3 has 4 fractional bits.
   wire [31:0] full={{c3,12'd0}}-{{{20-width}'d0,p3}};
   wire inc=full[15] && (full[16] || |full[14:0]);
   always @(posedge clk) if(ce) begin
      {{c1,slope1}} <= (|d[36:20]) ? {20+width}'d0 : segment(d[19:12]);
      k1 <= correction(d[11:5]);
      raw1 <= d[11:0];
      c2 <= c1;
      slope2 <= slope1;
      f2 <= raw1 + {{6'd0,k1}};
      c3 <= c2;
      p3 <= slope2 * f2;
      z <= full[31:16] + {{15'd0,inc}};
   end
 end endgenerate
endmodule
"""


def wide_core(source):
    def replace(before, after):
        nonlocal source
        if source.count(before) != 1:
            raise ValueError(before)
        source = source.replace(before, after)
    # D remains compatible with existing registration of the 35-bit product.
    replace("wire [15:0] a;", """wire [15:0] a_code;
 // Nearest conversion from gain 65535 to Q16, including 65535 -> 65536.
 wire [16:0] a={1'b0,a_code}+{16'd0,a_code[15]};""")
    replace(".alpha(a),.denom(sum)", ".alpha(a_code),.denom(sum)")
    replace("reg [15:0] alpha[0:15];","reg [16:0] alpha[0:15];")
    replace("dval={sum,1'b0}+ds[34:14]+(ds[13] && (ds[14] || |ds[12:0]));",
            "dval={2'd0,sum}+{2'd0,ds[34:16]}+(ds[15] && (ds[16] || |ds[14:0]));")
    replace("8*32768*65535 = 2^34-2^18. Only the PV write port sees the quantizer.",
            "8*65535*65535 = 34358689800. DROP controls the divider shift.\n // Storage drops DROP+1 bits because the numerator's scale doubled.")
    replace(".raw(result[37*j+:34])",".raw(result[37*j+:35])")
    replace("result[37*j+34+:3]!==3'b000 || (^result[37*j+:34])===1'bx ||",
            "result[37*j+35+:2]!==2'b00 || (^result[37*j+:35])===1'bx ||")
    replace("result[37*j+:34]>34'd17179607040","result[37*j+:35]>35'd34358689800")
    replace("// Restore the implicit power of two once, before the original satdiv.",
            "// satdiv forms 2*U. Use U=C<<10 for a full numerator C<<11.")
    replace("// Compact PV storage for DROP=5,10,14. Inputs are unsigned full block sums.",
            "// Storage RNE after 11 bits, satdiv forms the last factor of 2.")
    replace("input wire [33:0] raw, output wire [33-DROP:0] b","input wire [34:0] raw, output wire [33-DROP:0] b")
    replace("raw[DROP-1] && (raw[DROP] || (|raw[DROP-2:0]))", "raw[DROP] && (raw[DROP+1] || (|raw[DROP-1:0]))")
    replace("raw[33:DROP]+round_up","raw[34:DROP+1]+round_up")
    replace("input wire [15:0] alpha, output reg [34-DROP:0] c","input wire [16:0] alpha, output reg [34-DROP:0] c")
    replace("reg [BW+15:0] scaled;", "reg [BW+16:0] scaled;")
    replace("scaled[14] && (scaled[15] || (|scaled[13:0]))", "scaled[15] && (scaled[16] || (|scaled[14:0]))")
    replace("scaled[BW+15:15]+round_up", "scaled[BW+16:16]+round_up")
    return source
