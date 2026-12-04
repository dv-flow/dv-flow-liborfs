// One write port, one read port over one OpenRAM sky130 macro
// (sky130_sram_1rw1r_44x64_8: port 0 used write-only, port 1 read-only).
// Both ports are synchronous: rdata is valid the cycle after raddr.
module sram_wrap (
  input         clk,
  input         we,
  input  [5:0]  waddr,
  input  [43:0] wdata,
  input  [5:0]  raddr,
  output [43:0] rdata
);
  wire [43:0] unused_dout0;
  sky130_sram_1rw1r_44x64_8 mem (
    .clk0(clk), .csb0(~we), .web0(1'b0), .wmask0(6'h3f),
    .addr0(waddr), .din0(wdata), .dout0(unused_dout0),
    .clk1(clk), .csb1(1'b0), .addr1(raddr), .dout1(rdata)
  );
endmodule
