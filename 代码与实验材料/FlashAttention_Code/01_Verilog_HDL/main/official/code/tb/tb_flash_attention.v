`timescale 1ns/1ps

// QKV数据通过目录build/下的q.mem、k.mem、v.mem输入，并按照expected.mem进行校验，每个文件包含512个16位数据（8.8定点数）。
module tb_flash_attention;
    localparam integer LANES          = 8;
    localparam integer ADDR_W         = 11;
    localparam integer DATA_W         = 16;
    localparam integer MATRIX_WORDS   = 512;
    localparam integer SRAM_WORDS     = 2048;
    localparam integer MAX_CYCLES     = 100000;
    localparam [ADDR_W-1:0] Q_BASE    = 11'd0;
    localparam [ADDR_W-1:0] K_BASE    = 11'd512;
    localparam [ADDR_W-1:0] V_BASE    = 11'd1024;
    localparam [ADDR_W-1:0] OUT_BASE  = 11'd1536;

    reg clk;
    reg rst_n;
    reg start;
    wire busy;
    wire done;

    wire                      dut_wr_mode;
    wire [LANES-1:0]          dut_en;
    wire [LANES*ADDR_W-1:0]   dut_addr;
    wire [LANES*DATA_W-1:0]   dut_wdata;

    reg                       tb_owns_sram;
    reg                       tb_wr_mode;
    reg [LANES-1:0]           tb_en;
    reg [LANES*ADDR_W-1:0]    tb_addr;
    reg [LANES*DATA_W-1:0]    tb_wdata;

    wire                     sram_wr_mode = tb_owns_sram ? tb_wr_mode : dut_wr_mode;
    wire [LANES-1:0]         sram_en      = tb_owns_sram ? tb_en      : dut_en;
    wire [LANES*ADDR_W-1:0]  sram_addr    = tb_owns_sram ? tb_addr    : dut_addr;
    wire [LANES*DATA_W-1:0]  sram_wdata   = tb_owns_sram ? tb_wdata   : dut_wdata;
    wire [LANES*DATA_W-1:0]  sram_rdata;

    reg [DATA_W-1:0] stimulus [0:OUT_BASE-1];
    reg [DATA_W-1:0] expected [0:MATRIX_WORDS-1];
    integer cycles;
    integer index;
    integer first;
    integer second;

    // flash_attention_top在时钟上升沿采样start和各矩阵的基地址。计算和写回期间由FA模块控制SRAM。
    // 输出O全部写回SRAM后，done拉高一拍，busy同时拉低，表示计算完成
    flash_attention_top dut (
        .clk(clk), .rst_n(rst_n), .start(start), .busy(busy), .done(done),
        .q_base_addr(Q_BASE), .k_base_addr(K_BASE), .v_base_addr(V_BASE),
        .out_base_addr(OUT_BASE), .sram_wr_mode(dut_wr_mode),
        .sram_en(dut_en), .sram_addr(dut_addr), .sram_wdata(dut_wdata),
        .sram_rdata(sram_rdata)
    );

    simple_sram_8port #(.DATA_W(DATA_W), .ADDR_W(ADDR_W), .DEPTH(SRAM_WORDS)) external_sram (
        .clk(clk), .wr_mode(sram_wr_mode), .en(sram_en), .addr(sram_addr),
        .wdata(sram_wdata), .rdata(sram_rdata)
    );

    always #5 clk = ~clk;

    // QKV数据预载到外部SRAM
    task load_inputs;
        integer address;
        integer lane;
        begin
            tb_wr_mode = 1'b1;
            tb_en = 8'hff;
            for (address = Q_BASE; address < OUT_BASE; address = address + LANES) begin
                for (lane = 0; lane < LANES; lane = lane + 1) begin
                    tb_addr[lane*ADDR_W +: ADDR_W] = address + lane;
                    tb_wdata[lane*DATA_W +: DATA_W] = stimulus[address + lane];
                end
                @(negedge clk);
            end
            tb_en = 8'd0;
            tb_wr_mode = 1'b0;
        end
    endtask

    // 校验SRAM地址冲突
    always @(posedge clk) begin
        if (rst_n && !tb_owns_sram && dut_wr_mode) begin
            for (first = 0; first < LANES; first = first + 1) begin
                if (dut_en[first]) begin
                    if ((^dut_addr[first*ADDR_W +: ADDR_W] === 1'bx) ||
                         dut_addr[first*ADDR_W +: ADDR_W] < OUT_BASE) begin
                        $display("FAIL: lane %0d writes outside O at address %0d",
                                 first, dut_addr[first*ADDR_W +: ADDR_W]);
                        $stop;
                    end
                    for (second = first + 1; second < LANES; second = second + 1) begin
                        if (dut_en[second] &&
                            dut_addr[first*ADDR_W +: ADDR_W] == dut_addr[second*ADDR_W +: ADDR_W]) begin
                            $display("FAIL: lanes %0d and %0d both write O address %0d",
                                     first, second, dut_addr[first*ADDR_W +: ADDR_W]);
                            $stop;
                        end
                    end
                end
            end
        end
    end

    task check_output;
        integer output_index;
        integer lane;
        integer mismatches;
        integer fd;
        reg [DATA_W-1:0] actual;
        begin
            fd = $fopen("build/rtl_output.mem", "w");
            if (fd == 0) begin
                $display("FAIL: cannot open build/rtl_output.mem");
                $stop;
            end

            mismatches = 0;
            tb_en = 8'hff;
            for (output_index = 0; output_index < MATRIX_WORDS; output_index = output_index + LANES) begin
                for (lane = 0; lane < LANES; lane = lane + 1)
                    tb_addr[lane*ADDR_W +: ADDR_W] = OUT_BASE + output_index + lane;
                #1;
                for (lane = 0; lane < LANES; lane = lane + 1) begin
                    actual = sram_rdata[lane*DATA_W +: DATA_W];
                    $fdisplay(fd, "%04x", actual);
                    if (actual !== expected[output_index + lane]) begin
                        if (mismatches < 16)
                            $display("FAIL: O[%0d] (SRAM word %0d) expected %04x, got %04x",
                                     output_index + lane, OUT_BASE + output_index + lane,
                                     expected[output_index + lane], actual);
                        mismatches = mismatches + 1;
                    end
                end
                @(negedge clk);
            end
            tb_en = 8'd0;
            $fclose(fd);
            if (mismatches != 0) begin
                $display("FAIL: %0d of %0d output words differ from golden",
                         mismatches, MATRIX_WORDS);
                $stop;
            end
        end
    endtask

    initial begin
        clk          = 1'b0;
        rst_n        = 1'b0;
        start        = 1'b0;
        tb_owns_sram = 1'b1;
        tb_wr_mode   = 1'b0;
        tb_en        = 8'd0;
        tb_addr      = 0;
        tb_wdata     = 0;

        // 启动前装载 Q、K、V。这些数据由Golden Model产出。
        $readmemh("build/q.mem", stimulus, Q_BASE, K_BASE - 1);
        $readmemh("build/k.mem", stimulus, K_BASE, V_BASE - 1);
        $readmemh("build/v.mem", stimulus, V_BASE, OUT_BASE - 1);
        $readmemh("build/expected.mem", expected);

        for (index = Q_BASE; index < OUT_BASE; index = index + 1) begin
            if ((^stimulus[index]) === 1'bx) begin
                $display("FAIL: missing or invalid Q/K/V data at word %0d", index);
                $stop;
            end
        end
        for (index = 0; index < MATRIX_WORDS; index = index + 1) begin
            if ((^expected[index]) === 1'bx) begin
                $display("FAIL: missing or invalid golden data at O[%0d]", index);
                $stop;
            end
        end

        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        load_inputs;

        tb_owns_sram = 1'b0;
        start = 1'b1;
        @(negedge clk);
        start = 1'b0;

        cycles = 1;
        while (done !== 1'b1 && cycles < MAX_CYCLES) begin
            @(negedge clk);
            cycles = cycles + 1;
        end
        if (done !== 1'b1 || busy !== 1'b0) begin
            $display("FAIL: DUT did not complete cleanly after %0d cycles", cycles);
            $stop;
        end

        tb_owns_sram = 1'b1;
        check_output;
        $display("PASS: all %0d output words match golden (%0d compute cycles)",
                 MATRIX_WORDS, cycles);
        $finish;
    end
endmodule
