from dv_flow.liborfs.orfs_power import parse_power, _tcl
from tests.unit.test_package import _load_orfs_pkg

# report_power + report_activity_annotation, OpenROAD 26Q4, gcd on sky130hd
# after Finish with an RTL VCD
_LOG = """\
[WARNING STA-2402] power activity propagation through registers did not converge after 50 passes.
Group                    Internal    Switching      Leakage        Total
                            Power        Power        Power        Power (Watts)
------------------------------------------------------------------------
Sequential           1.459045e-03 7.979987e-06 2.897552e-10 1.467025e-03  46.1%
Combinational        3.572598e-04 2.750309e-04 1.472615e-09 6.322921e-04  19.9%
Clock                5.726090e-04 5.094233e-04 5.151030e-11 1.082032e-03  34.0%
Macro                0.000000e+00 0.000000e+00 0.000000e+00 0.000000e+00   0.0%
Pad                  0.000000e+00 0.000000e+00 0.000000e+00 0.000000e+00   0.0%
------------------------------------------------------------------------
Total                2.388913e-03 7.924341e-04 1.813883e-09 3.181349e-03 100.0%
                            75.1%        24.9%         0.0%
vcd           112
unannotated  1164
"""


def test_power_registered():
    assert 'orfs.Power' in _load_orfs_pkg().task_m


def test_parse_power():
    r = parse_power(_LOG)
    assert r["total_w"] == 3.181349e-03
    assert r["internal_w"] == 2.388913e-03
    assert r["switching_w"] == 7.924341e-04
    assert r["leakage_w"] == 1.813883e-09
    assert set(r["groups"]) == {"sequential", "combinational", "clock", "macro", "pad"}
    assert r["groups"]["clock"]["total_w"] == 1.082032e-03
    assert r["annotation"] == {"pins_vcd": 112, "pins_unannotated": 1164}


def test_tcl_routed_with_vcd():
    t = _tcl("6_final.odb", "6_1_fill.sdc", "6_final.spef", "/w/a.vcd", "tb/dut")
    assert "load_design 6_final.odb 6_1_fill.sdc" in t
    assert "read_spef $::env(RESULTS_DIR)/6_final.spef" in t
    assert "read_vcd -scope tb/dut {/w/a.vcd}" in t


def test_tcl_synth_default_activity():
    t = _tcl("1_synth.odb", "1_synth.sdc", "", "", "")
    assert "read_spef" not in t and "read_vcd" not in t
    assert "report_power" in t
