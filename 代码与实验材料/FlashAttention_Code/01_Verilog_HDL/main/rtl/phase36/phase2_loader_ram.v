`timescale 1ns/1ps
// Phase-2 external SRAM read loader + Q/A/B row caches.
// External SRAM is used in read-only mode (wr_mode is tied low by the fixture).
// Each cache is 32 rows x 128 bits; a load transaction is 32 read beats of
// 8 lanes x 16 bits. Bank states: 0 EMPTY, 1 LOADING, 2 READY, 3 READING.
module phase2_loader #(
    parameter ADDR_W = 11,
    parameter DEPTH = 2048,
    parameter ENABLE_PREFETCH = 1
) (
    input  wire                 clk,
    input  wire                 rst_n,

    // start/base latch (rising edge accepted when idle and all banks EMPTY)
    input  wire                 start,
    input  wire [ADDR_W-1:0]    q_base_addr,
    input  wire [ADDR_W-1:0]    k_base_addr,
    input  wire [ADDR_W-1:0]    v_base_addr,

    // external SRAM read master (read-only, no write outputs)
    output wire [7:0]           ext_en,
    output wire [8*ADDR_W-1:0]  ext_addr,
    input  wire [127:0]         ext_rdata,
    input  wire                 ext_stall,

    // load command
    input  wire                 load_valid,
    output wire                 load_ready,
    input  wire [1:0]           load_kind,   // 0=Q, 1=A(K), 2=B(V)
    input  wire                 load_blk,    // qb for Q, kb for A/B
    output reg                  load_done_valid,
    output reg  [1:0]           load_done_kind,
    output reg                  load_done_blk,

    // bank acquire / release
    input  wire                 use_valid,
    output wire                 use_ready,
    input  wire [1:0]           use_kind,
    input  wire                 use_blk,     // expected tag
    input  wire                 rel_valid,
    output wire                 rel_ready,
    input  wire [1:0]           rel_kind,
    input  wire                 rel_blk,     // expected tag

    // cache read ports (protected: only legal when READING and tag matches)
    input  wire                 q_rd_req,
    input  wire [4:0]           q_rd_row,
    input  wire                 q_rd_tag,
    output wire [127:0]         q_rd_data,
    output wire                 q_rd_ok,
    input  wire                 a_rd_req,
    input  wire [4:0]           a_rd_row,
    input  wire                 a_rd_tag,
    output wire [127:0]         a_rd_data,
    output wire                 a_rd_ok,
    input  wire                 b_rd_req,
    input  wire [4:0]           b_rd_row,
    input  wire                 b_rd_tag,
    output wire [127:0]         b_rd_data,
    output wire                 b_rd_ok,

    // bank status
    output wire [1:0]           q_state,
    output wire                 q_tag,
    output wire [1:0]           a_state,
    output wire                 a_tag,
    output wire [1:0]           b_state,
    output wire                 b_tag,

    // debug / events
    output wire                 loading,
    output wire [1:0]           load_kind_r,
    output wire                 load_blk_r,
    output wire [4:0]           beat_r,
    output wire [15:0]          dbg_total_beats,
    output wire [7:0]           dbg_done_count,
    output wire [15:0]          dbg_stall_cycles,
    output wire [15:0]          dbg_use_count,
    output wire [15:0]          dbg_rel_count,
    output wire                 cfg_prefetch_en,

    // sticky protocol error record
    output reg                  err_valid,
    output reg  [4:0]           err_code,
    output reg  [1:0]           err_kind,
    output reg                  err_tag,
    output reg  [4:0]           err_row,
    output reg  [7:0]           err_count,
    input  wire                 err_clear
);
    localparam [1:0] KIND_Q = 2'd0, KIND_A = 2'd1, KIND_B = 2'd2;
    localparam [1:0] ST_EMPTY = 2'd0, ST_LOADING = 2'd1,
                     ST_READY = 2'd2, ST_READING = 2'd3;

    localparam [4:0] C_NONE = 5'd0,
                     C_LOAD_BAD_KIND = 5'd1,
                     C_LOAD_UNSTARTED = 5'd2,
                     C_LOAD_BANK_NOT_EMPTY = 5'd3,
                     C_START_WHILE_BUSY = 5'd4,
                     C_USE_BAD_KIND = 5'd5,
                     C_USE_NOT_READY = 5'd6,
                     C_USE_TAG_MISMATCH = 5'd7,
                     C_USE_ALREADY_READING = 5'd8,
                     C_REL_NOT_READING = 5'd9,
                     C_REL_TAG_MISMATCH = 5'd10,
                     C_REL_BAD_KIND = 5'd11,
                     C_READ_Q_NOT_READING = 5'd12,
                     C_READ_Q_TAG = 5'd13,
                     C_READ_A_NOT_READING = 5'd14,
                     C_READ_A_TAG = 5'd15,
                     C_READ_B_NOT_READING = 5'd16,
                     C_READ_B_TAG = 5'd17,
                     C_ADDR_OUT_OF_RANGE = 5'd18;

    reg                  started;
    reg [ADDR_W-1:0]     q_base_r, k_base_r, v_base_r;
    reg [1:0]            q_state_r, a_state_r, b_state_r;
    reg                  q_tag_r, a_tag_r, b_tag_r;
    reg                  loading_r;
    reg [1:0]            cur_kind;
    reg                  cur_blk;
    reg [4:0]            beat;
    reg [15:0]           total_beats;
    reg [7:0]            done_count;
    reg [15:0]           stall_cycles;
    reg [15:0]           use_count;
    reg [15:0]           rel_count;

    (* ram_style = "distributed" *) reg [127:0] q_cache [0:31];
    (* ram_style = "distributed" *) reg [127:0] a_cache [0:31];
    (* ram_style = "distributed" *) reg [127:0] b_cache [0:31];

    wire load_kind_ok = (load_kind == KIND_Q) || (load_kind == KIND_A) || (load_kind == KIND_B);
    wire use_kind_ok  = (use_kind  == KIND_Q) || (use_kind  == KIND_A) || (use_kind  == KIND_B);
    wire rel_kind_ok  = (rel_kind  == KIND_Q) || (rel_kind  == KIND_A) || (rel_kind  == KIND_B);

    wire [1:0] load_tgt_state = (load_kind == KIND_Q) ? q_state_r :
                                (load_kind == KIND_A) ? a_state_r : b_state_r;
    wire [1:0] use_tgt_state  = (use_kind == KIND_Q) ? q_state_r :
                                (use_kind == KIND_A) ? a_state_r : b_state_r;
    wire       use_tgt_tag    = (use_kind == KIND_Q) ? q_tag_r :
                                (use_kind == KIND_A) ? a_tag_r : b_tag_r;
    wire [1:0] rel_tgt_state  = (rel_kind == KIND_Q) ? q_state_r :
                                (rel_kind == KIND_A) ? a_state_r : b_state_r;
    wire       rel_tgt_tag    = (rel_kind == KIND_Q) ? q_tag_r :
                                (rel_kind == KIND_A) ? a_tag_r : b_tag_r;

    assign load_ready = started && !loading_r && load_kind_ok && (load_tgt_state == ST_EMPTY);
    assign use_ready  = use_kind_ok && (use_tgt_state == ST_READY) && (use_tgt_tag == use_blk);
    assign rel_ready  = rel_kind_ok && (rel_tgt_state == ST_READING) && (rel_tgt_tag == rel_blk);

    // External lane address generation: base + block*256 + in-block offset.
    // Set up beat zero on command acceptance. Freeze on external stall.
    wire new_bases = start && !busy_all;
    wire [ADDR_W-1:0] cmd_base =
        (load_kind == KIND_Q) ? (new_bases ? q_base_addr : q_base_r) :
        (load_kind == KIND_A) ? (new_bases ? k_base_addr : k_base_r) :
                                (new_bases ? v_base_addr : v_base_r);
    wire [ADDR_W:0] block_start = {1'b0,cmd_base} + (load_blk ? 12'd256 : 12'd0);
    wire [8*ADDR_W-1:0] addr_w;
    wire [7:0] en_w;
    wire addr_any_bad;
    genvar li;
    generate
        for (li=0; li<8; li=li+1) begin : g_lane
            localparam [ADDR_W:0] OFF_V=li, OFF_QK=li*32;
            reg [ADDR_W:0] addr_r;
            always @(posedge clk) begin
                if (load_valid && load_ready)
                    addr_r <= block_start + ((load_kind == KIND_B) ? OFF_V : OFF_QK);
                else if (loading_r && !ext_stall && !addr_any_bad && beat != 31)
                    addr_r <= addr_r + ((cur_kind == KIND_B) ? 12'd8 : 12'd1);
            end
            assign addr_w[li*ADDR_W +: ADDR_W] = addr_r[ADDR_W-1:0];
            if (li==7) begin : g_last
                localparam [ADDR_W:0] LIMIT = DEPTH;
                assign addr_any_bad = (addr_r >= LIMIT);
            end
        end
    endgenerate
    assign en_w = (loading_r && !ext_stall && !addr_any_bad) ? 8'hff : 8'h00;
    assign ext_en = en_w;
    assign ext_addr = addr_w;

    // Protected cache read ports.
    assign q_rd_ok = (q_state_r == ST_READING) && (q_tag_r == q_rd_tag);
    assign a_rd_ok = (a_state_r == ST_READING) && (a_tag_r == a_rd_tag);
    assign b_rd_ok = (b_state_r == ST_READING) && (b_tag_r == b_rd_tag);
    assign q_rd_data = (q_rd_req && q_rd_ok) ? q_cache[q_rd_row] : 128'd0;
    assign a_rd_data = (a_rd_req && a_rd_ok) ? a_cache[a_rd_row] : 128'd0;
    assign b_rd_data = (b_rd_req && b_rd_ok) ? b_cache[b_rd_row] : 128'd0;

    // Status / debug outputs.
    assign q_state = q_state_r;
    assign q_tag = q_tag_r;
    assign a_state = a_state_r;
    assign a_tag = a_tag_r;
    assign b_state = b_state_r;
    assign b_tag = b_tag_r;
    assign loading = loading_r;
    assign load_kind_r = cur_kind;
    assign load_blk_r = cur_blk;
    assign beat_r = beat;
    assign dbg_total_beats = total_beats;
    assign dbg_done_count = done_count;
    assign dbg_stall_cycles = stall_cycles;
    assign dbg_use_count = use_count;
    assign dbg_rel_count = rel_count;
    assign cfg_prefetch_en = ENABLE_PREFETCH;

    wire busy_all = loading_r || (q_state_r != ST_EMPTY) || (a_state_r != ST_EMPTY) || (b_state_r != ST_EMPTY);

    // Combinational error event selection (priority order).
    reg [4:0] ev_code;
    reg [1:0] ev_kind;
    reg       ev_tag;
    reg [4:0] ev_row;
    always @* begin
        ev_code = C_NONE;
        ev_kind = 2'd0;
        ev_tag = 1'b0;
        ev_row = 5'd0;
        if (loading_r && !ext_stall && addr_any_bad) begin
            ev_code = C_ADDR_OUT_OF_RANGE; ev_kind = cur_kind; ev_tag = cur_blk; ev_row = beat;
        end else if (start && busy_all) begin
            ev_code = C_START_WHILE_BUSY;
        end else if (load_valid && !started) begin
            ev_code = C_LOAD_UNSTARTED; ev_kind = load_kind; ev_tag = load_blk;
        end else if (load_valid && started && !load_kind_ok) begin
            ev_code = C_LOAD_BAD_KIND; ev_kind = load_kind; ev_tag = load_blk;
        end else if (load_valid && started && !loading_r && load_kind_ok &&
                     (load_tgt_state != ST_EMPTY)) begin
            ev_code = C_LOAD_BANK_NOT_EMPTY; ev_kind = load_kind; ev_tag = load_blk;
        end else if (use_valid && !use_kind_ok) begin
            ev_code = C_USE_BAD_KIND; ev_kind = use_kind; ev_tag = use_blk;
        end else if (use_valid && use_kind_ok && ((use_tgt_state == ST_EMPTY) ||
                                                  (use_tgt_state == ST_LOADING))) begin
            ev_code = C_USE_NOT_READY; ev_kind = use_kind; ev_tag = use_blk;
        end else if (use_valid && use_kind_ok && (use_tgt_state == ST_READING)) begin
            ev_code = (use_tgt_tag == use_blk) ? C_USE_ALREADY_READING : C_USE_TAG_MISMATCH;
            ev_kind = use_kind; ev_tag = use_blk;
        end else if (use_valid && use_kind_ok && (use_tgt_state == ST_READY) &&
                     (use_tgt_tag != use_blk)) begin
            ev_code = C_USE_TAG_MISMATCH; ev_kind = use_kind; ev_tag = use_blk;
        end else if (rel_valid && !rel_kind_ok) begin
            ev_code = C_REL_BAD_KIND; ev_kind = rel_kind; ev_tag = rel_blk;
        end else if (rel_valid && rel_kind_ok && (rel_tgt_state != ST_READING)) begin
            ev_code = C_REL_NOT_READING; ev_kind = rel_kind; ev_tag = rel_blk;
        end else if (rel_valid && rel_kind_ok && (rel_tgt_state == ST_READING) &&
                     (rel_tgt_tag != rel_blk)) begin
            ev_code = C_REL_TAG_MISMATCH; ev_kind = rel_kind; ev_tag = rel_blk;
        end else if (q_rd_req && (q_state_r != ST_READING)) begin
            ev_code = C_READ_Q_NOT_READING; ev_kind = KIND_Q; ev_tag = q_rd_tag; ev_row = q_rd_row;
        end else if (q_rd_req && (q_state_r == ST_READING) && (q_tag_r != q_rd_tag)) begin
            ev_code = C_READ_Q_TAG; ev_kind = KIND_Q; ev_tag = q_rd_tag; ev_row = q_rd_row;
        end else if (a_rd_req && (a_state_r != ST_READING)) begin
            ev_code = C_READ_A_NOT_READING; ev_kind = KIND_A; ev_tag = a_rd_tag; ev_row = a_rd_row;
        end else if (a_rd_req && (a_state_r == ST_READING) && (a_tag_r != a_rd_tag)) begin
            ev_code = C_READ_A_TAG; ev_kind = KIND_A; ev_tag = a_rd_tag; ev_row = a_rd_row;
        end else if (b_rd_req && (b_state_r != ST_READING)) begin
            ev_code = C_READ_B_NOT_READING; ev_kind = KIND_B; ev_tag = b_rd_tag; ev_row = b_rd_row;
        end else if (b_rd_req && (b_state_r == ST_READING) && (b_tag_r != b_rd_tag)) begin
            ev_code = C_READ_B_TAG; ev_kind = KIND_B; ev_tag = b_rd_tag; ev_row = b_rd_row;
        end
    end

    // Data arrays have no reset. The control block invalidates all tags.
    // Writes are gated by the real external read grant (en_w[0:7] all-ones)
    // and are one-hot across the three cache banks.
    wire cache_we_q = rst_n && en_w[0] && (cur_kind == KIND_Q);
    wire cache_we_a = rst_n && en_w[0] && (cur_kind == KIND_A);
    wire cache_we_b = rst_n && en_w[0] && (cur_kind == KIND_B);
    always @(posedge clk) begin
        if (cache_we_q)
            q_cache[beat] <= ext_rdata;
        if (cache_we_a)
            a_cache[beat] <= ext_rdata;
        if (cache_we_b)
            b_cache[beat] <= ext_rdata;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            started <= 1'b0;
            q_base_r <= {ADDR_W{1'b0}};
            k_base_r <= {ADDR_W{1'b0}};
            v_base_r <= {ADDR_W{1'b0}};
            q_state_r <= ST_EMPTY; a_state_r <= ST_EMPTY; b_state_r <= ST_EMPTY;
            q_tag_r <= 1'b0; a_tag_r <= 1'b0; b_tag_r <= 1'b0;
            loading_r <= 1'b0;
            cur_kind <= 2'd0;
            cur_blk <= 1'b0;
            beat <= 5'd0;
            total_beats <= 16'd0;
            done_count <= 8'd0;
            stall_cycles <= 16'd0;
            use_count <= 16'd0;
            rel_count <= 16'd0;
            load_done_valid <= 1'b0;
            load_done_kind <= 2'd0;
            load_done_blk <= 1'b0;
            err_valid <= 1'b0;
            err_code <= C_NONE;
            err_kind <= 2'd0;
            err_tag <= 1'b0;
            err_row <= 5'd0;
            err_count <= 8'd0;
        end else begin
            load_done_valid <= 1'b0;

            // sticky error record
            if (err_clear) begin
                err_valid <= 1'b0;
                err_code <= C_NONE;
                err_kind <= 2'd0;
                err_tag <= 1'b0;
                err_row <= 5'd0;
                err_count <= 8'd0;
            end else if (ev_code != C_NONE) begin
                if (!err_valid) begin
                    err_valid <= 1'b1;
                    err_code <= ev_code;
                    err_kind <= ev_kind;
                    err_tag <= ev_tag;
                    err_row <= ev_row;
                end
                err_count <= err_count + 8'd1;
            end

            // latch bases on start
            if (start && !busy_all) begin
                q_base_r <= q_base_addr;
                k_base_r <= k_base_addr;
                v_base_r <= v_base_addr;
                started <= 1'b1;
            end

            // load transaction progression / new command
            if (load_valid && load_ready) begin
                loading_r <= 1'b1;
                cur_kind <= load_kind;
                cur_blk <= load_blk;
                beat <= 5'd0;
                case (load_kind)
                    KIND_Q: begin q_state_r <= ST_LOADING; q_tag_r <= load_blk; end
                    KIND_A: begin a_state_r <= ST_LOADING; a_tag_r <= load_blk; end
                    default: begin b_state_r <= ST_LOADING; b_tag_r <= load_blk; end
                endcase
            end else if (loading_r) begin
                if (ext_stall) begin
                    stall_cycles <= stall_cycles + 16'd1;
                end else if (addr_any_bad) begin
                    // abort safely without issuing an invalid SRAM read
                    loading_r <= 1'b0;
                    beat <= 5'd0;
                    case (cur_kind)
                        KIND_Q: begin q_state_r <= ST_EMPTY; q_tag_r <= 1'b0; end
                        KIND_A: begin a_state_r <= ST_EMPTY; a_tag_r <= 1'b0; end
                        default: begin b_state_r <= ST_EMPTY; b_tag_r <= 1'b0; end
                    endcase
                end else begin
                    total_beats <= total_beats + 16'd1;
                    if (beat == 5'd31) begin
                        loading_r <= 1'b0;
                        beat <= 5'd0;
                        case (cur_kind)
                            KIND_Q: q_state_r <= ST_READY;
                            KIND_A: a_state_r <= ST_READY;
                            default: b_state_r <= ST_READY;
                        endcase
                        load_done_valid <= 1'b1;
                        load_done_kind <= cur_kind;
                        load_done_blk <= cur_blk;
                        done_count <= done_count + 8'd1;
                    end else begin
                        beat <= beat + 5'd1;
                    end
                end
            end

            // acquire / release transitions
            if (use_valid && use_ready) begin
                use_count <= use_count + 16'd1;
                case (use_kind)
                    KIND_Q: q_state_r <= ST_READING;
                    KIND_A: a_state_r <= ST_READING;
                    default: b_state_r <= ST_READING;
                endcase
            end
            if (rel_valid && rel_ready) begin
                rel_count <= rel_count + 16'd1;
                case (rel_kind)
                    KIND_Q: begin q_state_r <= ST_EMPTY; q_tag_r <= 1'b0; end
                    KIND_A: begin a_state_r <= ST_EMPTY; a_tag_r <= 1'b0; end
                    default: begin b_state_r <= ST_EMPTY; b_tag_r <= 1'b0; end
                endcase
            end
        end
    end

`ifndef SYNTHESIS
    // Write-enable / cache-bank invariants.
    always @(posedge clk) begin
        if ((en_w != 8'h00) && (en_w != 8'hff))
            $error("loader: en_w must be all-zero or all-one, got %02h", en_w);
        if (en_w[0] && ext_stall)
            $error("loader: cache fill granted while external bus stalled");
        if (en_w[0] && addr_any_bad)
            $error("loader: cache fill granted for out-of-range address");
        if (!rst_n && (en_w[0] || cache_we_q || cache_we_a || cache_we_b))
            $error("loader: cache write during reset");
        if ((cache_we_q && cache_we_a) || (cache_we_q && cache_we_b) ||
            (cache_we_a && cache_we_b))
            $error("loader: cache banks written simultaneously");
        if (en_w[0] && !(cache_we_q || cache_we_a || cache_we_b))
            $error("loader: granted beat does not select a cache bank");
        if (cache_we_q && q_rd_ok)
            $error("loader: Q cache read/fill collision");
        if (cache_we_a && a_rd_ok)
            $error("loader: A cache read/fill collision");
        if (cache_we_b && b_rd_ok)
            $error("loader: B cache read/fill collision");
    end
`endif
endmodule
