from dv_flow.liborfs.orfs_synth_report import parse_report
from tests.unit.test_package import _load_orfs_pkg

# Report section as printed by OpenROAD 26Q4 for gcd on sky130hd
_LOG = """\
QOR_BEGIN
Design area 2489 um^2 100% utilization.
QOR cell_count 253
QOR ff_count 35
worst slack max -2.7642
tns max -102.2234
core_clock period_min = 3.86 fmax = 258.79
vclk_core_clock period_min = 0.00 fmax = inf
QOR_END
"""


def test_synth_report_registered():
    assert 'orfs.SynthReport' in _load_orfs_pkg().task_m


def test_parse_report():
    r = parse_report(_LOG)
    assert r == {
        "cell_area_um2": 2489.0,
        "cell_count": 253,
        "ff_count": 35,
        "wns_ps": -2764.2,
        "tns_ps": -102223.4,
        "min_period_ps": 3860.0,
    }


def test_parse_report_older_area_format_and_positive_slack():
    r = parse_report("Design area 12.5 u^2 3% utilization.\n"
                     "worst slack 0.1234\ntns 0.0000\n")
    assert r["cell_area_um2"] == 12.5
    assert r["wns_ps"] == 123.4
    assert r["tns_ps"] == 0.0


def test_parse_report_sdc_clock():
    r = parse_report("QOR clock core_clock 2.0000 0\n"
                     "QOR clock vclk_core_clock 2.0000 1\n")
    assert r["sdc_period_ps"] == 2000.0
    assert "sdc_period_ps" not in parse_report("QOR clock vclk 1.0 1\n")
