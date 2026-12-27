"""Integer interval check behind the absolute error bound of wide's writeback.

Checks both endpoints of rigorous enclosures. No Float64 exponential is used.
For d>=2^20 E(d)=0 and the target exp decreases to zero, so the last enclosure
and the zero endpoint suffice. The only inputs are the lane's integer formula.
"""
from fractions import Fraction
from math import factorial
from model import exponent, np, ref
import json

G,H,S = 65535,65536,1 << 80


def proof():
    # Alternating Taylor bounds for exp(-1/65536), then positive interval products.
    p = sum(Fraction((-1)**j, H**j*factorial(j)) for j in range(6))
    rlo = int(p*S)
    rhi = -int(-(p+Fraction(1,H**6*factorial(6)))*S//1)
    lo=hi=S
    codes = exponent(np.arange(1048577),"wide")
    assert codes[0] == G and codes[-1]==0
    min_p = min_a = S*H*1000000
    for i,raw in enumerate(codes.tolist()):
        a = raw+(raw>>15)
        # |P-G*t| <= 0.532+1.1t, G*|A/H-t| <= 0.532+2.101t.
        # Convex functions minus an affine envelope attain their max at an endpoint.
        for t in (lo,hi):
            margin_p = (532*S + 1100*t) - 1000*abs(raw*S - G*t)
            margin_a = H*(532*S + 2101*t) - 1000*G*abs(a*S - H*t)
            if margin_p < 0 or margin_a < 0:
                raise ArithmeticError((i,raw,a,t,margin_p,margin_a))
            min_p = min(min_p,margin_p)
            min_a = min(min_a,margin_a)
        if i+1<len(codes):
            lo,hi = lo*rlo//S,(hi*rhi+S-1)//S
    assert 0 <= lo <= hi <= S
    # Constants are fractions in code units.
    cp, bp, ba = Fraction(532,1000), Fraction(11,10), Fraction(2101,1000)
    da = Fraction(41,10**6)
    assert (cp+ba)/G < da
    upper = 15*cp + da*7*(cp+bp)
    assert bp < upper and 7*cp+bp+ba < upper
    total = upper + Fraction(1,2) + Fraction(3*1024,G)
    assert total < 9
    return dict(checked=len(codes),scale=S,ratio_low=rlo,ratio_high=rhi,
        final_low=lo,final_high=hi,min_p_margin_numer=min_p,min_a_margin_numer=min_a,
        codes_u16be_sha256=ref.sha(codes.astype(">u2").tobytes()),
        exponent_bound=str(upper),pre_round_bound=str(total),pre_round_bound_decimal=float(total),
        post_round_code_limit=9)


if __name__ == "__main__":
    print(json.dumps(proof(),indent=2))
