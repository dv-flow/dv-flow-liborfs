from dv_flow.liborfs.orfs_compare import merge_rows, compare, to_markdown, to_csv
from tests.unit.test_package import _load_orfs_pkg

_TOOLS = {"openroad": "26Q4-2219", "yosys": "Yosys 0.71"}


def _qor(design, clk, area, period, ffs=10, tools=_TOOLS):
    return {"design": design, "clock_target_ps": clk, "cell_area_um2": area,
            "cell_count": 100, "ff_count": ffs, "wns_ps": clk - period,
            "achieved_period_ps": period, "liberty": ["tt.lib"],
            "platform": "sky130hd", "tools": tools,
            "settings": {"stage": "synth", "abc_clock_period_ps": str(clk)}}


def _pwr(design, clk, total):
    return {"design": design, "clock_target_ps": clk, "total_w": total,
            "internal_w": total / 2, "switching_w": total / 2, "leakage_w": 1e-9,
            "platform": "sky130hd", "tools": {"openroad": "26Q4-2219"},
            "stage": "6_final.odb", "parasitics": "spef",
            "activity": {"source": "vcd"}}


_ROWS = [{"task": "ref-report", "name": "ref", "role": "reference",
          "cycles_per_block": 17},
         {"task": "v-report", "name": "v", "cycles_per_block": 17}]


def test_compare_registered():
    assert 'orfs.Compare' in _load_orfs_pkg().task_m


def test_merge_qor_and_power():
    rows = merge_rows([("p.ref-report", "qor", _qor("top", 2000, 1000.0, 2000.0)),
                       ("p.ref-power", "power", _pwr("top", 2000, 2e-3))],
                      [{"task": "ref-report", "name": "ref", "role": "reference",
                        "cycles_per_block": 2}])
    # power row is unlisted, so it is named after the design: a separate row
    assert [r["name"] for r in rows] == ["ref", "top"]
    rows = merge_rows([("p.ref-report", "qor", _qor("top", 2000, 1000.0, 2000.0)),
                       ("p.ref-power", "power", _pwr("top", 2000, 2e-3))])
    assert len(rows) == 1
    r = rows[0]
    assert r["area_um2"] == 1000.0 and r["power_total_w"] == 2e-3
    assert r["fmax_mhz"] == 500.0
    assert r["sources"] == {"qor": "p.ref-report", "power": "p.ref-power"}


def test_area_time_and_deltas():
    rows = merge_rows([("p.ref-report", "qor", _qor("a", 2000, 1000.0, 2000.0)),
                       ("p.v-report", "qor", _qor("b", 2000, 700.0, 2040.0))], _ROWS)
    doc = compare(rows, 5.0)
    ref, v = doc["rows"]
    assert ref["role"] == "reference" and ref["area_time"] == 1000.0 * 34.0
    assert v["throughput_mblk_s"] == round(1e3 / (2.04 * 17), 2)
    assert v["delta_pct"]["area_um2"] == -30.0
    assert v["delta_pct"]["achieved_period_ps"] == 2.0
    assert "achieved_period_ps" in v["noise"] and "area_um2" not in v["noise"]
    assert v["flags"] == []


def test_nearest_reference_clock_and_flags():
    other = dict(_TOOLS, yosys="Yosys 0.50")
    rows = merge_rows([("ref-report", "qor", _qor("a", 2000, 1000.0, 2000.0)),
                       ("ref-report", "qor", _qor("a", 4000, 800.0, 3000.0)),
                       ("v-report", "qor", _qor("b", 3500, 600.0, 3000.0, tools=other))],
                      _ROWS)
    doc = compare(rows)
    v = [r for r in doc["rows"] if r["name"] == "v"][0]
    assert v["reference"] == {"name": "ref", "clock_target_ps": 4000}
    assert v["delta_pct"]["area_um2"] == -25.0
    assert v["flags"] == ["qor tools differs from reference"]
    # the per-clock ABC period is not a fixed setting
    assert all(r["flags"] == [] for r in doc["rows"] if r["name"] == "ref")


def test_markdown_and_csv():
    rows = merge_rows([("ref-report", "qor", _qor("a", 2000, 1000.0, 2000.0)),
                       ("v-report", "qor", _qor("b", 2000, 990.0, 2500.0))], _ROWS)
    doc = compare(rows)
    md = to_markdown(doc)
    assert "| ref (ref) | 2000 |" in md
    assert "area -1.0%~" in md and "achieved_period +25.0%," in md
    csv = to_csv(doc).splitlines()
    assert csv[0].startswith("name,role,clock_target_ps,achieved_period_ps")
    assert csv[2].startswith("v,variant,2000,2500.0")
