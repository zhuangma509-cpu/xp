"""Timing transformations, restricted to the fixed course path."""

def q_forward(s, once):
    # The SRAM address follows the previous cycle and rd is a registered word.
    # The matching response is still written into the cache on this edge.
    s = once(s, ' wire ready_for_job=', """ wire hit_q=!pv && rsp_valid && rsp_kind==0 && rsp_line=={group_id,beat};
 wire hit_k=!pv && rsp_valid && rsp_kind==1 && rsp_line=={key_id,beat};
 // Require the entire earlier prefix in storage, even when this response matches.
 wire [7:0] qk_need=group_id?(key_id?8'd128:8'd97+beat):
                              (key_id?8'd65+beat:8'd33+beat);
 wire forwardable=(hit_q||hit_k) && returned+8'd1==qk_need;
 wire ready_for_job=""")
    start, end = s.index('                       // Q0/K0'), s.index(' wire issue=')
    s = s[:start] + """                       (returned>=qk_need || forwardable);
""" + s[end:]
    s = once(s, 'qm[{group_id,beat}][16*j+:16];', '(hit_q ? rd[16*j+:16] : qm[{group_id,beat}][16*j+:16]);')
    return once(s, ':km[{key_id,beat}];', ':(hit_k ? rd : km[{key_id,beat}]);')


def pv_forward(s, once):
    s = once(s, ' wire take=', """ // Bypass only the second operand on the first half of the matching
 // pair. The same word is committed to bank 1 for its high half.
 wire pv_match=pop && tag[4] && tag[2] && keep && part==0 &&
               !svalid[slot] && fvalid[slot] && owner0[slot]==h &&
               {out_row[3],tag[1:0],out_row[2:0]}==h;
 wire take=""")
    s = once(s, '(missing1 || (svalid[slot] && owner1[slot]==h))',
             '(missing1 || pv_match || (svalid[slot] && owner1[slot]==h))')
    if 'compact[BW' in s:
        return once(s, 'second[slot][BW*col+:BW];',
                    '(pv_match ? compact[BW*j+:BW] : second[slot][BW*col+:BW]);')
    return once(s, 'second[slot][37*col+:35]', '(pv_match ? result[37*j+:35] : second[slot][37*col+:35])')


def wave_forward(s, once, stream=False):
    if stream:
        # There is no user-visible stall request. A second tester deliberately
        # injects a hidden stall to show why this option does not generalize.
        s = once(s, ' assign in_ready=rst_n && ((left!=0) || reserved<=DEPTH-8);',
                 ' assign in_ready=rst_n;')
        s = s[:s.index(' reg [295+TAG+3:0] fifo')] + """ // Fixed, dense, always-granted mode only. The paired banks must
 // accept the gathered row on this edge. Never use this with an arbiter.
 assign {out_tag,idx,data}={row_tag,row_num,aligned};
 assign row_valid=rst_n && push;
`ifndef SYNTHESIS
 always @(posedge clk) if(row_valid && row_ready!==1'b1)
   $fatal(1,"unbuffered wave backpressure");
`endif
endmodule
"""
        return s.replace(' reg [CW-1:0] reserved, filled;', ' wire [CW-1:0] reserved=0, filled=0;')
    s = once(s, ' assign {out_tag,idx,data}=fifo[rd];', """ // Empty FIFO may fall through. A stalled row is always put in the FIFO.
 wire pass=(filled==0) && push;
 wire put_fifo=push && !(pass && row_ready);
 wire get_fifo=pop && !pass;
 assign {out_tag,idx,data}=pass ? {row_tag,row_num,aligned} : fifo[rd];""")
    s = once(s, 'row_valid=rst_n && filled!=0;', 'row_valid=rst_n && (filled!=0 || push);')
    s = once(s, 'filled<=filled+push-pop;', 'filled<=filled+put_fifo-get_fifo;')
    s = once(s, 'if(push) begin', 'if(put_fifo) begin')
    return once(s, 'if(pop) rd<=', 'if(get_fifo) rd<=')


def late_clamp(s, once):
    # A pure 16-bit quotient can only overflow if x>=2^16; the final RNE
    # increment can also overflow at floor(x)=65535. Saturate both cases.
    s = s[:s.index('//')] + '// Delay the overflow flag independently of restoring arithmetic.\n' + s[s.index('module satdiv'):]
    s = once(s, "    wire [36:0] maxn={d,16'd0}-{16'd0,d};", """    wire overflow[0:16];
    assign overflow[0]=n[36:16]>=d;""")
    s = once(s, 'assign work[0]=n>=maxn ? maxn:n;', 'assign work[0]=n;')
    s = once(s, '            reg [36:0] nw;', """            reg ov;
            always @(posedge clk) if(ce) ov<=overflow[i];
            assign overflow[i+1]=ov;
            reg [36:0] nw;""")
    s = once(s, '            assign work[i+1]=step_result;', """            assign overflow[i+1]=overflow[i];
            assign work[i+1]=step_result;""")
    return once(s, '    assign y=work[16][15:0]+((r2>den[16])||((r2==den[16])&&work[16][0]));',
                """    wire up=(r2>den[16]) || ((r2==den[16]) && work[16][0]);
    wire [16:0] rounded={1'b0,work[16][15:0]}+up;
    assign y=(overflow[16] || rounded[16]) ? 16'hffff : rounded[15:0];""")
