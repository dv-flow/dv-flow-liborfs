"""
orfs.Power — power report (OpenSTA report_power), with or without a VCD.

Takes the upstream stage's results: after Finish it loads 6_final.odb +
6_1_fill.sdc and reads 6_final.spef (extracted parasitics, propagated
clocks); after any other stage it loads that stage's odb and matching sdc
with no parasitics. Activity comes from a VCD when one is given (the `vcd`
param, or an input FileSet of filetype `vcd`), read with
`read_vcd -scope <vcd_scope>`; otherwise OpenSTA's default activity is used
and the JSON says so. OpenSTA turns VCD toggle counts into rates using the
VCD's own time base, so the bench's clock should run at the SDC period.

Writes power.json:

  design, clock_target_ps, internal_w, switching_w, leakage_w, total_w,
  groups {sequential, combinational, clock, ...: {internal_w, ...}},
  activity {source: vcd|default, vcd, scope, pins_vcd, pins_unannotated, ...},
  parasitics, stage, tools

Emits an orfsPower FileSet pointing to <rundir>/power.json.
"""
import json
import os
import re
from dv_flow.mgr import TaskDataResult, FileSet, TaskMarker, SeverityE
from .orfs_util import (
    get_scripts_dir, get_platform_dir, extract_design_config, get_odb_path,
    build_env, run_openroad, stage_link_inputs, get_upstream_results,
)
from .orfs_log_parser import parse_log
from .orfs_synth_report import _version

_NUM = r"([0-9.]+(?:[eE][+-]?\d+)?)"


def parse_power(text: str) -> dict:
    """Parse report_power's group table and report_activity_annotation."""
    r = {"groups": {}}
    for m in re.finditer(r"^(\w+)\s+%s\s+%s\s+%s\s+%s" % ((_NUM,) * 4),
                         text, re.M):
        vals = {"internal_w": float(m.group(2)),
                "switching_w": float(m.group(3)),
                "leakage_w": float(m.group(4)),
                "total_w": float(m.group(5))}
        name = m.group(1).lower()
        if name == "total":
            r.update(vals)
        else:
            r["groups"][name] = vals
    ann = {}
    for key in ("vcd", "unannotated", "constant", "clock", "input", "default"):
        m = re.search(r"^%s\s+(\d+)\s*$" % key, text, re.M)
        if m:
            ann["pins_" + key] = int(m.group(1))
    if ann:
        r["annotation"] = ann
    return r


def _tcl(odb, sdc, spef, vcd, scope):
    lines = ["source $::env(SCRIPTS_DIR)/load.tcl",
             "load_design %s %s" % (odb, sdc)]
    if spef:
        lines += ["set_propagated_clock [all_clocks]",
                  "read_spef $::env(RESULTS_DIR)/%s" % spef]
    if vcd:
        lines.append("read_vcd %s{%s}" % ("-scope %s " % scope if scope else "",
                                          vcd))
    lines += ['puts "POWER_BEGIN"',
              "report_power -digits 6",
              "report_activity_annotation",
              'puts "POWER_END"']
    return "\n".join(lines) + "\n"


def _pick_inputs(up, input_odb):
    """(odb, sdc, spef) basenames in the upstream results dir."""
    if os.path.isfile(os.path.join(up, "6_final.odb")):
        spef = "6_final.spef" if os.path.isfile(
            os.path.join(up, "6_final.spef")) else ""
        return "6_final.odb", "6_1_fill.sdc", spef
    odb = os.path.basename(input_odb)
    sdc = os.path.splitext(odb)[0] + ".sdc"
    if not os.path.isfile(os.path.join(up, sdc)):
        sdc = "1_synth.sdc"
    return odb, sdc, ""


async def Power(ctxt, input) -> TaskDataResult:
    p = input.params
    scripts_dir  = get_scripts_dir(p.flow_home)
    platform_dir = get_platform_dir(input)
    design_cfg   = extract_design_config(input)
    input_odb    = get_odb_path(input)
    up = get_upstream_results(input)

    vcd = p.vcd
    for item in input.inputs:
        if getattr(item, 'filetype', None) == "vcd" and getattr(item, 'files', None):
            vcd = os.path.join(item.basedir, item.files[0])
    if vcd and not os.path.isabs(vcd):
        vcd = os.path.abspath(os.path.join(input.srcdir, vcd))
    markers = []
    if vcd and not os.path.isfile(vcd):
        return TaskDataResult(status=1, output=[], markers=[TaskMarker(
            severity=SeverityE.Error, msg="Power: VCD not found: %s" % vcd)])

    odb, sdc, spef = _pick_inputs(up, input_odb)
    env = build_env(platform_dir, design_cfg, {}, input.rundir, scripts_dir)
    stage_link_inputs(env, *[os.path.join(up, f) for f in (odb, sdc, spef) if f])

    tcl = os.path.join(input.rundir, "power.tcl")
    with open(tcl, "w") as f:
        f.write(_tcl(odb, sdc, spef, vcd, p.vcd_scope))
    log = "power.log"
    status = await run_openroad(ctxt, env, tcl, "power", log)
    log_path = os.path.join(input.rundir, "logs", log)
    if not os.path.isfile(log_path):
        log_path = os.path.join(input.rundir, log)
    markers += parse_log(log_path) if os.path.isfile(log_path) else []
    if status:
        return TaskDataResult(status=status, output=[], markers=markers)

    with open(log_path) as f:
        text = f.read()
    m = re.search(r"POWER_BEGIN(.*)POWER_END", text, re.S)
    res = {"design": design_cfg.design_name,
           "clock_target_ps": design_cfg.clock_period_ps}
    res.update(parse_power(m.group(1) if m else text))
    res["activity"] = {"source": "vcd" if vcd else "default (OpenSTA input activity)",
                       "vcd": vcd, "scope": p.vcd_scope if vcd else ""}
    if "annotation" in res:
        res["activity"].update(res.pop("annotation"))
    res["stage"] = odb
    res["parasitics"] = ("spef (%s)" % spef) if spef else "none (ideal clocks)"
    res["platform"] = env.get("PLATFORM", os.path.basename(platform_dir))
    res["tools"] = {"openroad": _version([env["OPENROAD_EXE"], "-version"])}
    if "total_w" not in res:
        markers.append(TaskMarker(severity=SeverityE.Error,
                                  msg="Power: could not parse report_power from %s"
                                  % log_path))
        status = 1

    with open(os.path.join(input.rundir, "power.json"), "w") as f:
        json.dump(res, f, indent=2)
    out = FileSet(src=input.name, filetype="orfsPower",
                  basedir=input.rundir, files=["power.json"])
    return TaskDataResult(status=status, output=[out],
                          changed=True, markers=markers)
