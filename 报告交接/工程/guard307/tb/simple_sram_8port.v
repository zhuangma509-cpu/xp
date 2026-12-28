`timescale 1ns/1ps

// 八个端口共享同一块存储。
// 所有启用端口共享读写模式。同一拍写入的地址必须互异。
// 第i路使用en[i]、addr[i*ADDR_W +: ADDR_W]和data[i*DATA_W +: DATA_W]。
module simple_sram_8port #(
    parameter DATA_W = 16,
    parameter ADDR_W = 9,
    parameter DEPTH  = 512
)(
    input                   clk,
    input                   wr_mode,
    input      [7:0]        en,
    input      [8*ADDR_W-1:0] addr,
    input      [8*DATA_W-1:0] wdata,
    output     [8*DATA_W-1:0] rdata
);
    reg [DATA_W-1:0] mem [0:DEPTH-1];
    integer lane;

    always @(posedge clk) begin
        if (wr_mode) begin
            for (lane = 0; lane < 8; lane = lane + 1) begin
                if (en[lane])
                    mem[addr[lane*ADDR_W +: ADDR_W]] <= wdata[lane*DATA_W +: DATA_W];
            end
        end
    end

    genvar port_idx;
    generate
        for (port_idx = 0; port_idx < 8; port_idx = port_idx + 1) begin : read_ports
            assign rdata[port_idx*DATA_W +: DATA_W] = (!wr_mode && en[port_idx]) ?
                mem[addr[port_idx*ADDR_W +: ADDR_W]] : {DATA_W{1'b0}};
        end
    endgenerate
endmodule
