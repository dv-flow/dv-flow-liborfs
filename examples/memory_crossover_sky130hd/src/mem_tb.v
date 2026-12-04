// Workload for every mem_wrap row: a write and a read every cycle, data and
// addresses from 32-bit LFSRs, 2000 cycles at the 20 ns SDC period.
// Size from -DDEPTH=<words> -DWIDTH=<bits> (default 64 x 32; up to 64 bits).
// Writes <VCD> (define it with -DVCD=\"x.vcd\"), scope mem_tb/dut.
`timescale 1ns/1ps
`ifndef DEPTH
`define DEPTH 64
`endif
`ifndef WIDTH
`define WIDTH 32
`endif
module mem_tb;
  localparam AW = $clog2(`DEPTH), W = `WIDTH;
  reg clk = 0;
  always #10 clk = ~clk;
  reg  [31:0] lfsr_a = 32'h1, lfsr_d = 32'hdeadbeef, lfsr_e = 32'h12345678;
  wire [63:0] data = {lfsr_e, lfsr_d};
  wire [W-1:0] rdata;
  mem_wrap dut (.clk(clk), .we(1'b1), .waddr(lfsr_a[AW-1:0]), .wdata(data[W-1:0]),
                .raddr(lfsr_a[16+AW-1:16]), .rdata(rdata));
  function [31:0] step(input [31:0] x);
    step = {x[30:0], x[31] ^ x[21] ^ x[1] ^ x[0]};
  endfunction
  always @(posedge clk) begin
    lfsr_a <= #1 step(lfsr_a);
    lfsr_d <= #1 step(lfsr_d);
    lfsr_e <= #1 step(lfsr_e);
  end
  initial begin
    $dumpfile(`VCD);
    $dumpvars(0, mem_tb.dut);
    repeat (2000) @(posedge clk);
    $finish;
  end
endmodule
