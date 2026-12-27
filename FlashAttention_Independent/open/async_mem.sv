`timescale 1ns/1ps
// Standalone behavioral scratchpad for the public protocol test.
// Disabled and write lanes return X so accidental read dependencies are visible.
module open_scratchpad #(parameter ADDR_W=11, DATA_W=16, DEPTH=2048) (
    input wire clk, wr_mode,
    input wire [7:0] en,
    input wire [8*ADDR_W-1:0] addr,
    input wire [8*DATA_W-1:0] wdata,
    output wire [8*DATA_W-1:0] rdata
);
    reg [DATA_W-1:0] mem [0:DEPTH-1];
    for (genvar port_id = 0; port_id < 8; port_id++) begin: ports
        wire [ADDR_W-1:0] loc = addr[port_id*ADDR_W+:ADDR_W];
        assign rdata[port_id*DATA_W+:DATA_W] = (en[port_id] && !wr_mode) ? mem[loc] : 'x;
        always @(posedge clk)
            if (en[port_id] && wr_mode)
                mem[loc] <= wdata[port_id*DATA_W+:DATA_W];
    end
endmodule
