`timescale 1ns/1ps
// Independent host read address, common single-clock write. 8-bank scratchpad. Each physical lane owns one LUTRAM bank.
module fa_bank (
    input wire clk, we, input wire [7:0] index, input wire [7:0] host_index,
    input wire [15:0] d, output wire [15:0] q, output wire [15:0] host_q
);
    (* ram_style = "distributed" *) reg [15:0] store [0:255];
    always @(posedge clk)
        if (we) store[index] <= d;
    assign q = store[index];
    assign host_q = store[host_index];
endmodule

module fa_sram_top (
    input wire clk, rst_n, start,
    input wire host_en, host_we,
    input wire [10:0] host_addr,
    input wire [15:0] host_wdata,
    output wire busy, done, host_ready,
    output wire [15:0] host_rdata
);
    wire wr;
    wire [7:0] en;
    wire [87:0] addr;
    wire [127:0] wd, rd;
    flash_attention_top #(.EXP_MODE(1)) dut(
        .clk(clk), .rst_n(rst_n), .start(start), .busy(busy), .done(done),
        .q_base_addr(11'd0), .k_base_addr(11'd512),
        .v_base_addr(11'd1024), .out_base_addr(11'd1536),
        .sram_wr_mode(wr), .sram_en(en), .sram_addr(addr),
        .sram_wdata(wd), .sram_rdata(rd)
    );

    // Q/K traverse 8 rows at a common column. V/O traverse 8 contiguous columns.
    function automatic [2:0] bank_number(input [10:0] a);
        bank_number = a[10] ? a[2:0] : a[7:5];
    endfunction
    function automatic [7:0] row_index(input [10:0] a);
        row_index = a[10] ? a[10:3] : {a[10:8], a[4:0]};
    endfunction

    // start takes priority on an idle edge. A host word is accepted iff ready && host_en.
    assign host_ready = rst_n && !busy && !start;
    wire host_write = host_ready && host_en && host_we;
    wire host_read = host_ready && host_en && !host_we;
    wire [2:0] host_bank = bank_number(host_addr);
    wire [127:0] bank_data, host_data;
    assign host_rdata = host_read ? host_data[16*host_bank+:16] : 16'd0;
    for (genvar i=0; i<8; i=i+1) begin : banks
        wire [10:0] a = addr[11*i+:11];
        wire [7:0] index = busy ? row_index(a) : row_index(host_addr);
        wire [15:0] d = busy ? wd[16*i+:16] : host_wdata;
        wire we = busy ? (wr && en[i]) : (host_write && host_bank == i);
        fa_bank bank_u(.clk(clk), .we(we), .index(index), .d(d), .q(bank_data[16*i+:16]),
                       .host_index(row_index(host_addr)), .host_q(host_data[16*i+:16]));
        assign rd[16*i+:16] = en[i] && !wr ? bank_data[16*i+:16] : 16'd0;
`ifndef SYNTHESIS
        always @(posedge clk) begin
            if (en[i] === 1'b1 && (!busy || !rst_n || bank_number(a) !== i[2:0]))
                $fatal(1, "Invalid lane binding bank=%0d word=%0d", i, a);
        end
`endif
    end
endmodule
