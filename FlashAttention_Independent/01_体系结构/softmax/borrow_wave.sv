// Trace replay at the ports of a real wave.sv. Tag[5] identifies reduction,
// tag[4]=1 keeps the original 8-beat framing. No modified PEs or FIFOs.
`timescale 1ns/1ps
module borrow_wave;
    reg clk=0;
    always #5 clk=~clk;
    reg reset_n,vin,pop_ready;
    reg [127:0] lhs,rhs;
    reg [5:0] tag,expect_tag;
    reg [2:0] expect_row;
    reg [295:0] expect_data;
    wire ready,valid;
    wire [295:0] data;
    wire [5:0] label;
    wire [2:0] row;
    wave #(.TAG(6),.DEPTH(25)) dut(clk,reset_n,vin,ready,lhs,rhs,tag,valid,pop_ready,data,label,row);
    integer fd,n,i,t,fire,push,pop,reserved,filled,frames,reds,vectors;
    initial begin
        frames=0; reds=0; vectors=0;
        fd=$fopen("wave.txt","r");
        if (!fd || $fscanf(fd,"%d",n)!=1) $fatal(1,"no test vectors");
        for(i=0;i<n;i=i+1) begin
            if($fscanf(fd,"%d %d %h %h %h %d %d %d %d %d %d %h %d %h",
                  t,vin,tag,lhs,rhs,pop_ready,fire,push,pop,reserved,filled,
                  expect_tag,expect_row,expect_data)!=14) $fatal(1,"short read");
            reset_n=t!=1;
            @(posedge clk);
            if(!reset_n) frames=frames+1;
            else begin
                if (dut.fire!==fire[0] || dut.push!==push[0] || dut.pop!==pop[0])
                    $fatal(1,"handshake at frame %0d t=%0d",frames,t);
                if (pop) begin
                    if ({label,row,data}!=={expect_tag,expect_row,expect_data})
                        $fatal(1,"row at frame %0d t=%0d",frames,t);
                    if (label[5]) reds=reds+1;
                end
                if (fire) vectors=vectors+1;
            end
            #1;
            if(dut.reserved!==reserved[4:0] || dut.filled!==filled[4:0])
                $fatal(1,"credit at frame %0d t=%0d",frames,t);
            @(negedge clk);
        end
        $display("WAVE frames=%0d beats=%0d reduced_rows=%0d edges=%0d",frames,vectors,reds,n);
        $finish;
    end
endmodule
