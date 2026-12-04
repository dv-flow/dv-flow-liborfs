`timescale 1ps/1ps
module gcd_tb;
  reg clk = 0, reset = 1, req_val = 0, resp_rdy = 1;
  reg [31:0] req_msg = 0;
  wire req_rdy, resp_val; wire [15:0] resp_msg;
  gcd dut(.clk(clk), .req_msg(req_msg), .req_rdy(req_rdy), .req_val(req_val),
          .reset(reset), .resp_msg(resp_msg), .resp_rdy(resp_rdy), .resp_val(resp_val));
  always #550 clk = ~clk;   // 1.1 ns: the SDC period
  integer n = 0;
  initial begin
    $dumpfile("gcd.vcd"); $dumpvars(0, gcd_tb);
    repeat (4) @(posedge clk); reset <= 0;
    while (n < 50) begin
      @(posedge clk);
      if (req_rdy && !req_val) begin req_msg <= $random; req_val <= 1; end
      else if (req_val && req_rdy) begin req_val <= 0; n = n + 1; end
    end
    $finish;
  end
endmodule
