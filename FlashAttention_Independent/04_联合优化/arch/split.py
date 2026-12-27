"""Reconfigure only the last eight PV jobs, using the same 64 MACs.

'half' cuts the vertical V stream once (4+4). 'middle' cuts at rows 2 and 6.
'pair' changes the selected
stream every second row (2+2+2+2). All QK and the first eight PV jobs keep
the original eight-neighbor vertical propagation. The secondary stream is
only a delayed input, never a second multiplier or second accumulator.
"""
def split_v(s, w, mode, once, natural=False):
    if mode not in ['half', 'pair', 'middle']:
        raise ValueError(mode)
    half = mode == 'half'
    # For a second-group PV tag, tag[1] selects the query half; tag[0]
    # selects the even/odd output column pair. Reconstruct logical h for
    # the result owner, the arithmetic, and the reorder buffer.
    src_row = 'R[1:0]' if half else 'R[2],R[0]'
    owner = ('{tag[3],tag[0],row[2],tag[1],row[1:0]}' if half else
             '{tag[3],tag[0],row[1],tag[1],row[2],row[0]}')
    order = (0,1,4,5,2,6,3,7) if half else (0,2,1,3,4,6,5,7)
    reorder = 'head[2:0]' if natural else 'paired_row(head[2:0])'
    output = ('{head[5],head[3],read_row[2],head[4],read_row[1:0]}' if half else
              '{head[5],head[3],read_row[1],head[4],read_row[2],read_row[0]}')
    if mode == 'middle':
        order = (0,2,1,3,6,4,7,5)
        owner = owner.replace('row[1]', '(row[1]^row[2])')
        output = output.replace('read_row[1]', '(read_row[1]^read_row[2])')
    s = once(s, ' wire [127:0] lhs,rhs;', """ // All V words have returned before group 1. Read two eight-word
 // vectors for each of these 64 beats. QK and group 0 are unchanged.
 wire [127:0] lhs,rhs,rhs_odd;
 wire split=pv && group_id;
 wire [1:0] v_slice=split ? {slice_id[0],1'b0} : slice_id;
 assign rhs_odd=vm[{key_id,beat[2:0],slice_id[0],1'b1}];""")
    s = once(s, 'wire [3:0] token={group_id,R};', 'wire [3:0] token=split ? {group_id,slice_id[1],'+src_row+'} : {group_id,R};')
    s = once(s, 'assign rhs=pv?vm[{key_id,beat[2:0],slice_id}]', 'assign rhs=pv?vm[{key_id,beat[2:0],v_slice}]')
    s = once(s, '},rv,accept,result,tag,row);', '},rv,accept,result,tag,row,rhs_odd);')
    name = '{out_row[3],tag[1:0],out_row[2:0]}'
    s = s.replace('owner0[put]<='+name, 'owner0[put]<=pv_owner')
    s = s.replace('owner1[put]<='+name, 'owner1[put]<=pv_owner')
    s = s.replace(name+'==h;', 'pv_owner==h;')
    s = once(s, ' reg [6:0] head;', ' wire [5:0] pv_owner=tag[3] ? '+owner+' : '+name+';\n reg [6:0] head;')
    sel = ''.join("     3'd%d: paired_row=3'd%d;\n"%(i,r) for i,r in enumerate(order))
    s = once(s, ''' wire [SLOT_BITS-1:0] slot=head[SLOT_BITS-1:0] & (packing!=0?63:15);
 wire [5:0] h=head[5:0];''', """ // Keep the physical slot indexed by job parity and physical row.
 // The logical h selects the correct alpha, denominator, and final address.
 function automatic [2:0] paired_row(input [2:0] raw);
   case(raw)
"""+sel+"""     default: paired_row=0;
   endcase
 endfunction
 wire [2:0] read_row=head[5] ? """+reorder+""" : head[2:0];
 wire [SLOT_BITS-1:0] slot={head[3],read_row};
 wire [5:0] h=head[5] ? """+output+""" : head[5:0];""")
    w = once(w, 'output wire [2:0] idx', 'output wire [2:0] idx,\n input wire [127:0] b_odd')
    switch = '(d==i+4)' if half else '((d==i+2)||(d==i+4)||(d==i+6))'
    if mode == 'middle':
        switch = '((d==i+2)||(d==i+6))'
    endpoint = 4 if half else 6
    w = once(w, '     for(d=1;d<=i+7;d=d+1) begin: step', """     wire [15:0] alternate[0:14];
     assign alternate[0]=b_odd[16*i+:16];
     for(d=1;d<=i+7;d=d+1) begin: step""")
    w = once(w, '       always @(posedge clk) begin x<=east[i][d-1]; y<=south[i][d-1]; end', """       // The tag reaches the selector with the d-1 cycle old input.
       // In ordinary jobs the vertical path always uses the preceding PE.
       wire swap;
       if("""+switch+""") begin: boundary
         assign swap=(labels[d-2][4:3]==2'b11);
       end else begin: contiguous
         assign swap=1'b0;
       end
       always @(posedge clk) begin
         x<=east[i][d-1];
         y<=swap ? alternate[d-1] : south[i][d-1];
       end
       if(d<i+"""+str(endpoint)+""") begin: delay_other
         reg [15:0] alt;
         always @(posedge clk) alt<=swap ? south[i][d-1] : alternate[d-1];
         assign alternate[d]=alt;
       end else begin: no_second
         assign alternate[d]=0;
       end""")
    if mode == 'middle' and natural:
        # Row 7 now produces query 15, column slice 2 (logical h=55).
        # Row 5 already produced h=63. Stopping there would discard two groups.
        if s.count('target==63') != 2:
            raise ValueError('Inspect drain and core stop for the changed final group')
        s=s.replace('target==63', "target==6'd55")
    return s,w
