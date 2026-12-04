"""
orfs.SynthReport — post-synthesis area and timing report (tier A).

After Finish (upstream results hold 6_final.odb) the same report is taken on
the routed design instead (tier B): 6_final.odb + 6_1_fill.sdc, propagated
clocks, 6_final.spef when present. cell_area_um2 then counts logic cells
and cell_count count logic cells
only (no fill, decap or tap cells); core_area_um2 / die_area_um2 are added.

Loads Synth's 1_synth.odb + 1_synth.sdc into OpenROAD (OpenSTA, no
placement: ideal clocks, no wire load), reports area, cell/FF counts and
WNS/TNS at the SDC's clock (clock_target_ps is the SDC's period), and writes qor.json:

  design, clock_target_ps, cell_area_um2, cell_count, ff_count,
  wns_ps, tns_ps, achieved_period_ps (= target - WNS), min_period_ps,
  clock_period_ps_config (only when the SDC's period differs from it),
  liberty, tools, settings

Emits an orfsQoR FileSet pointing to <rundir>/qor.json.
"""
import json
import os
import re
import subprocess
from dv_flow.mgr import TaskDataResult, FileSet, TaskMarker, SeverityE
from .orfs_util import (
    get_scripts_dir, get_platform_dir, extract_design_config, get_odb_path,
    build_env, run_openroad, stage_link_inputs, get_upstream_results,
)
from .orfs_log_parser import parse_log

_TCL_LOAD = """\
source $::env(SCRIPTS_DIR)/load.tcl
load_design 1_synth.odb 1_synth.sdc
"""

_TCL_ROUTED = """\
set block [ord::get_db_block]
set dbu [$block getDbUnitsPerMicron]
set la 0.0
set lc 0
foreach inst [$block getInsts] {
  set m [$inst getMaster]
  if {![regexp {fill|decap|tap} [$m getName]]} {
    set la [expr {$la + double([$m getWidth]) * [$m getHeight] / $dbu / $dbu}]
    incr lc
  }
}
puts "QOR logic_area $la"
puts "QOR logic_cells $lc"
set c [$block getCoreArea]
puts "QOR core_area [expr {double([$c dx]) * [$c dy] / $dbu / $dbu}]"
set d [$block getDieArea]
puts "QOR die_area [expr {double([$d dx]) * [$d dy] / $dbu / $dbu}]"
"""

_TCL = """\
puts "QOR_BEGIN"
report_design_area
puts "QOR cell_count [llength [get_cells *]]"
puts "QOR ff_count [llength [all_registers -cells]]"
report_worst_slack -max -digits 4
report_tns -digits 4
report_clock_min_period
foreach c [all_clocks] {
  puts "QOR clock [get_name $c] [get_property $c period] [get_property $c is_virtual]"
}
puts "QOR_END"
report_checks -path_delay max -fields {fanout cap slew} -digits 3
"""


def parse_report(text: str) -> dict:
    """Parse the OpenROAD report printed by _TCL. Times are ns in the log."""
    r = {}
    m = re.search(r"Design area\s+([0-9.eE+-]+)\s+um?\^2", text)
    if m:
        r["cell_area_um2"] = float(m.group(1))
    for key in ("cell_count", "ff_count"):
        m = re.search(r"QOR %s (\d+)" % key, text)
        if m:
            r[key] = int(m.group(1))
    m = re.search(r"worst slack(?: max)?\s+([0-9.eE+-]+|INF)", text)
    if m and m.group(1) != "INF":
        r["wns_ps"] = round(float(m.group(1)) * 1000.0, 1)
    m = re.search(r"\btns(?: max)?\s+([0-9.eE+-]+)", text)
    if m:
        r["tns_ps"] = round(float(m.group(1)) * 1000.0, 1)
    periods = [float(x) for x in
               re.findall(r"period_min\s*=\s*([0-9.eE+-]+)", text)]
    if periods:
        r["min_period_ps"] = round(max(periods) * 1000.0, 1)
    clocks = re.findall(r"QOR clock (\S+) ([0-9.eE+-]+) (\d)", text)
    real = [float(p) for _, p, virt in clocks if virt == "0"]
    if real:
        r["sdc_period_ps"] = round(min(real) * 1000.0, 1)
    for key in ("logic_area", "core_area", "die_area"):
        m = re.search(r"QOR %s ([0-9.eE+-]+)" % key, text)
        if m:
            r[key + "_um2"] = round(float(m.group(1)), 1)
    m = re.search(r"QOR logic_cells (\d+)", text)
    if m:
        r["logic_cells"] = int(m.group(1))
    return r


def _version(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except Exception as e:  # tool missing: record, don't fail the report
        return "unknown (%s)" % e


async def SynthReport(ctxt, input) -> TaskDataResult:
    p = input.params
    scripts_dir  = get_scripts_dir(p.flow_home)
    platform_dir = get_platform_dir(input)
    design_cfg   = extract_design_config(input)
    input_odb    = get_odb_path(input)

    env = build_env(platform_dir, design_cfg, {}, input.rundir, scripts_dir)
    up = get_upstream_results(input)
    routed = os.path.isfile(os.path.join(up, "6_final.odb"))
    if routed:
        spef = "6_final.spef" if os.path.isfile(
            os.path.join(up, "6_final.spef")) else ""
        stage_link_inputs(env, *[os.path.join(up, f) for f in
                                 ("6_final.odb", "6_1_fill.sdc", spef) if f])
        load = "source $::env(SCRIPTS_DIR)/load.tcl\n" \
               "load_design 6_final.odb 6_1_fill.sdc\n" \
               "set_propagated_clock [all_clocks]\n"
        if spef:
            load += "read_spef $::env(RESULTS_DIR)/%s\n" % spef
        load += _TCL_ROUTED
    else:
        stage_link_inputs(env, input_odb, os.path.join(up, "1_synth.sdc"))
        load = _TCL_LOAD

    tcl = os.path.join(input.rundir, "synth_report.tcl")
    with open(tcl, "w") as f:
        f.write(load + _TCL)
    log = "1_report.log"
    status = await run_openroad(ctxt, env, tcl, "1_report", log)
    log_path = os.path.join(input.rundir, "logs", log)
    if not os.path.isfile(log_path):
        log_path = os.path.join(input.rundir, log)
    markers = parse_log(log_path) if os.path.isfile(log_path) else []
    if status:
        return TaskDataResult(status=status, output=[], markers=markers)

    with open(log_path) as f:
        text = f.read()
    qor = {"design": design_cfg.design_name,
           "clock_target_ps": design_cfg.clock_period_ps}
    qor.update(parse_report(text))
    # WNS is measured against the SDC's clock, which need not follow
    # clock_period_ps (a fixed-period SDC): the target is the SDC's period.
    sdc_ps = qor.pop("sdc_period_ps", None)
    if sdc_ps is not None and sdc_ps != qor["clock_target_ps"]:
        clk_warn = ("SynthReport: SDC clock period %g ps differs from "
                       "clock_period_ps %s; using the SDC's"
                       % (sdc_ps, qor["clock_target_ps"]))
        qor["clock_period_ps_config"] = qor["clock_target_ps"]
        qor["clock_target_ps"] = sdc_ps
    else:
        clk_warn = None
    if "wns_ps" in qor and qor["clock_target_ps"]:
        qor["achieved_period_ps"] = round(qor["clock_target_ps"] - qor["wns_ps"], 1)
    qor["liberty"] = [os.path.basename(x) for x in env.get("LIB_FILES", "").split()]
    qor["platform"] = env.get("PLATFORM", os.path.basename(platform_dir))
    qor["tools"] = {
        "openroad": _version([env["OPENROAD_EXE"], "-version"]),
        "yosys": _version([env["YOSYS_EXE"], "-V"]),
        "orfs_scripts": scripts_dir,
    }
    qor["settings"] = {"stage": "synth", "parasitics": "none (ideal clocks)",
                       "abc_clock_period_ps": env.get("ABC_CLOCK_PERIOD_IN_PS", "")}
    if routed:
        qor["settings"].update(
            stage="finish",
            parasitics=("spef (%s), propagated clocks" % spef) if spef
            else "none (propagated clocks)")
        if "logic_area_um2" in qor:
            qor["cell_area_um2_with_fill"] = qor.get("cell_area_um2")
            qor["cell_area_um2"] = qor.pop("logic_area_um2")
        if "logic_cells" in qor:
            qor["cell_count_with_fill"] = qor.get("cell_count")
            qor["cell_count"] = qor.pop("logic_cells")
    missing = [k for k in ("cell_area_um2", "cell_count", "ff_count", "wns_ps")
               if k not in qor]
    if clk_warn:
        markers.append(TaskMarker(severity=SeverityE.Warning, msg=clk_warn))
    if missing:
        markers.append(TaskMarker(severity=SeverityE.Error,
                                  msg="SynthReport: could not parse %s from %s"
                                  % (", ".join(missing), log_path)))
        status = 1

    with open(os.path.join(input.rundir, "qor.json"), "w") as f:
        json.dump(qor, f, indent=2)
    out = FileSet(src=input.name, filetype="orfsQoR",
                  basedir=input.rundir, files=["qor.json"])
    return TaskDataResult(status=status, output=[out],
                          changed=True, markers=markers)
