from dv_flow.liborfs.orfs_generate_ram import (
    parse_ram_log, ram_name, _tcl, SKY130_LAYERS)
from tests.unit.test_package import _load_orfs_pkg

# GenerateRam's log, OpenROAD 26Q4, 32x64 1W1R on sky130hd (trimmed)
_LOG_FF = """\
RAM_DIE 770.04 89.76
RAM_CELLS 7111 69118.79 64499.36
RAM_MASTER sky130_fd_sc_hd__dfxtp_1 2048
RAM_MASTER sky130_fd_sc_hd__ebufn_1 2048
RAM_READ_BEGIN
             3.3232   data arrival time
            -3.3232   data arrival time
RAM_READ_END
RAM_WRITE_BEGIN
             0.4642   data arrival time
  -0.1764    4.8236   library setup time
            -0.4642   data arrival time
RAM_WRITE_END
RAM_POWER_BEGIN
Total                7.906969e-04 9.950696e-04 2.536002e-08 1.785792e-03 100.0%
RAM_POWER_END
"""

# latch storage: report_checks prints the setup line the other way round
_LOG_LATCH_WRITE = """\
RAM_WRITE_BEGIN
             0.5081   data arrival time
            -0.5081   data arrival time
library setup time                     -0.2876
RAM_WRITE_END
"""

_CFG = {"LIB_FILES": "/p/lib/a.lib", "TECH_LEF": "/p/lef/t.tlef",
        "SC_LEF": "/p/lef/m.lef", "FILL_CELLS": "fill_1 fill_2",
        "TAP_CELL_NAME": "tap_1"}


def test_generate_ram_registered():
    assert 'orfs.GenerateRam' in _load_orfs_pkg().task_m


def test_ram_name():
    assert ram_name(32, 64, "ff") == "ram32x64_1w1r_ff"
    assert ram_name(16, 8, "latch", 1, 2) == "ram16x8_1w2r_latch"


def test_parse_ff():
    r = parse_ram_log(_LOG_FF)
    assert r["die_um"] == [770.04, 89.76]
    assert abs(r["die_area_um2"] - 69118.79) < 0.01
    assert r["instances"] == 7111
    assert r["logic_area_um2"] == 64499.36
    assert r["masters"]["sky130_fd_sc_hd__dfxtp_1"] == 2048
    assert r["read_access_ps"] == 3323.2
    assert r["write_arrival_ps"] == 464.2
    assert r["write_setup_ps"] == 176.4
    assert r["leakage_w"] == 2.536002e-08
    assert r["power_default_activity"]["total_w"] == 1.785792e-03


def test_parse_latch_setup():
    r = parse_ram_log(_LOG_LATCH_WRITE)
    assert r["write_setup_ps"] == 287.6
    assert r["write_arrival_ps"] == 508.1


def test_parse_empty():
    assert parse_ram_log("") == {}


def test_tcl():
    t = _tcl(_CFG, "ram32x64_1w1r_ff", 32, 64, 1, 1, "dfxtp_1",
             SKY130_LAYERS, 5.0, 15)
    assert "read_liberty /p/lib/a.lib" in t
    assert "read_lef /p/lef/t.tlef" in t
    assert ("generate_ram -name ram32x64_1w1r_ff -word_size 64 -num_words 32"
            " -w_ports 1 -r_ports 1") in t
    assert "-storage_cell dfxtp_1" in t
    assert "-routing_layer {met1 0.48}" in t
    assert "-filler_cells {fill_1 fill_2}" in t
    assert "-tapcell tap_1 -max_tap_dist 15" in t
    assert "create_clock -name clk -period 5 [get_ports clk]" in t
    for out in ("write_abstract_lef ram32x64_1w1r_ff.lef",
                "write_verilog ram32x64_1w1r_ff.v",
                "-write_behavioral_verilog ram32x64_1w1r_ff_beh.v",
                "write_timing_model -library_name ram32x64_1w1r_ff ram32x64_1w1r_ff.lib"):
        assert out in t


def test_trim_power_pins_keeps_met3():
    from dv_flow.liborfs.orfs_generate_ram import trim_power_pins
    lef = ("MACRO r\n  PIN D\n    DIRECTION INPUT ;\n    PORT\n      LAYER met2 ;\n"
           "        RECT 0 0 1 1 ;\n    END\n  END D\n"
           "  PIN VPWR\n    USE POWER ;\n    PORT\n      LAYER met3 ;\n        RECT 0 5 1 6 ;\n"
           "      LAYER met1 ;\n        RECT 0 7 1 8 ;\n    END\n  END VPWR\n"
           "  OBS\n    LAYER li1 ;\n     RECT 0 0 9 9 ;\n  END\nEND r\n")
    out = trim_power_pins(lef)
    vpwr = out[out.index("PIN VPWR"):out.index("END VPWR")]
    assert "met3" in vpwr and "met1" not in vpwr
    obs = out[out.index("OBS"):]
    assert "LAYER met1" in obs and "RECT 0 7 1 8" in obs
    assert "LAYER met2" in out[:out.index("END D")]   # signal pins untouched


def test_trim_power_pins_joins_edge_stubs():
    from dv_flow.liborfs.orfs_generate_ram import trim_power_pins
    lef = ("MACRO r\n  PIN VPWR\n    USE POWER ;\n    PORT\n      LAYER met3 ;\n"
           "        RECT 40.34 9.76 40.64 10.24 ;\n        RECT 0 9.76 0.3 10.24 ;\n"
           "        RECT 0 29.76 0.3 30.24 ;\n        RECT 40.34 29.76 40.64 30.24 ;\n"
           "      LAYER met1 ;\n        RECT 0 7 1 8 ;\n    END\n  END VPWR\n"
           "  OBS\n    LAYER li1 ;\n     RECT 0 0 9 9 ;\n  END\nEND r\n")
    out = trim_power_pins(lef)
    vpwr = out[out.index("PIN VPWR"):out.index("END VPWR")]
    assert "RECT  0 9.76 40.64 10.24 ;" in vpwr
    assert "RECT  0 29.76 40.64 30.24 ;" in vpwr
    assert vpwr.count("RECT") == 2
