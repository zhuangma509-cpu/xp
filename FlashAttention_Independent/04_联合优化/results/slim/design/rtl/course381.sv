`timescale 1ns/1ps
// Fixed-read, four-lane implementation. Keep the original course pinout.
// Retire the next requested address as soon as the corresponding row segment
// is present, bypassing on an exact match with the incoming result.
module flash_attention_top #(parameter EXP_MODE=1) (
    input clk, rst_n, start, output busy, done,
    input [10:0] q_base_addr, k_base_addr, v_base_addr, out_base_addr,
    output sram_wr_mode, output [7:0] sram_en, output [87:0] sram_addr,
    output [127:0] sram_wdata, input [127:0] sram_rdata
);
    wire core_busy, core_done, wr;
    wire [7:0] en;
    wire [87:0] addr;
    wire [127:0] wd;
    reg [127:0] response;
    reg [10:0] base;
    reg [5:0] head;
    reg [63:0] valid;
    wire [127:0] saved;
    reg active, complete;
    wire accept=rst_n && start && !active;
    wire [10:0] offset=addr[10:0]-base;
    wire [5:0] incoming;
    wire bypass=wr && incoming==head;
    wire store=wr && !bypass;
    wire read_req=!wr && |en;
    wire retire=rst_n && active && !read_req && (valid[head] || bypass);
    wire finish=retire && head==6'd63;

    online #(.E(EXP_MODE),.LANES(4),.SLOT_BITS(4)) core(
        .clk(clk),.rst_n(rst_n),.start(accept),.allow(1'b1),
        .front(1'b1),.pairing(1'b1),.early(1'b1),.gap(5'd0),
        .shortcut(2'd0),.vpolicy(2'd0),.packing(2'd0),.prune(1'b0),
        .qbase(q_base_addr),.kbase(k_base_addr),.vbase(v_base_addr),.obase(out_base_addr),
        .busy(core_busy),.done(core_done),.wr(wr),.en(en),
        .commit_idx(incoming),.save(store),.save_idx(incoming[4:0]),.load_idx(head[4:0]),.saved(saved),
        .addr(addr),.wd(wd),.rd(response)
    );

    // No storage write on bypass. Simultaneous storage read/write therefore
    // always use different indices. Payload needs no reset, valid does.
    always @(posedge clk) begin
        if (rst_n && read_req) response<=sram_rdata;
        `ifndef SYNTHESIS
        if (rst_n && store && valid[incoming^6'd32]!==1'b0) $fatal(1,"folded ROB collision");
        if (rst_n && store && retire && incoming[4:0]==head[4:0]) $fatal(1,"same slot ROB");
`endif
        if (!rst_n) begin
            active<=0; complete<=0; head<=0; valid<=0; base<=0;
        end else begin
            complete<=finish;
            if (accept) begin
                active<=1; head<=0; valid<=0; base<=out_base_addr;
            end else begin
                if (store) valid[incoming]<=1;
                if (retire) begin
                    valid[head]<=0;
                    head<=head+1'b1;
                    if (finish) active<=0;
                end
            end
        end
    end

    assign busy=active;
    assign done=complete;
    assign sram_wr_mode=retire;
    assign sram_en={8{retire || (rst_n && read_req)}};
    assign sram_wdata=bypass ? wd : saved;
    for (genvar p=0; p<8; p=p+1) begin : lane
        localparam [10:0] LANE=p;
        assign sram_addr[11*p+:11]=retire ?
            base+{2'b00,head,3'b000}+LANE : addr[11*p+:11];
    end
endmodule
