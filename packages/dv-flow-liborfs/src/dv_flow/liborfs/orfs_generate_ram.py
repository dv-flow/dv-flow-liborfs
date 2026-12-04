"""
orfs.GenerateRam — a standard-cell RAM from OpenROAD's `generate_ram`.

Builds a placed and routed RAM block from the platform's own cells: storage
in flip-flops (`storage: ff`) or latches (`storage: latch`), `words` x `bits`,
`w_ports` write and `r_ports` read ports (asynchronous read). Needs only the
platform (no DesignConfig): it reads the platform's liberty, tech LEF and
cell LEF, and takes the tap and filler cells from its config.mk. The layer
settings default to sky130's (the values OpenROAD's own sky130hd ram test
uses); other platforms must give them.

Writes, under <rundir>/:

  <name>.lef        abstract LEF (a macro for Floorplan)
  <name>.lib        timing model (OpenSTA write_timing_model, clock at
                    `clock_period_ps`, no parasitics)
  <name>.v          gate netlist of platform cells (can be flattened into a
                    parent instead of used as a macro)
  <name>_beh.v      behavioral Verilog with the same ports (for simulation)
  <name>.def, <name>.odb
  ram.json          settings, die and cell area, cell counts, storage cells,
                    read access time, write setup, leakage, tools

Emits an orfsMacro FileSet (lef, lib; basedir = rundir) and a verilogSimModel
FileSet (the behavioral model; for benches, so synthesis keeps the macro a black box).
"""
import json
import os
import re
import shutil
from dv_flow.mgr import TaskDataResult, FileSet, TaskMarker, SeverityE
from .orfs_util import get_platform_dir, parse_platform_config
from .orfs_log_parser import parse_log
from .orfs_synth_report import _version

# OpenROAD src/ram/test/make_8x8.tcl (sky130hd)
SKY130_LAYERS = {"routing_layer": "met1 0.48",
                 "ver_layer": "met2 0.48 40",
                 "hor_layer": "met3 0.48 20"}

STORAGE_CELLS = {"sky130hd": {"ff": "sky130_fd_sc_hd__dfxtp_1",
                              "latch": "sky130_fd_sc_hd__dlxtp_1"}}

_NUM = r"(-?[0-9.]+(?:[eE][+-]?\d+)?)"


def ram_name(words, bits, storage, w_ports=1, r_ports=1):
    return "ram%dx%d_%dw%dr_%s" % (words, bits, w_ports, r_ports, storage)


def _platform_name(cfg, platform_dir):
    return cfg.get("PLATFORM") or os.path.basename(os.path.normpath(platform_dir))


def _tcl(cfg, name, words, bits, w_ports, r_ports, storage_cell, layers,
         period_ns, max_tap_dist):
    libs = cfg["LIB_FILES"].split()
    lines = ["read_liberty %s" % l for l in libs]
    lines += ["read_lef %s" % cfg["TECH_LEF"]]
    lines += ["read_lef %s" % l for l in cfg["SC_LEF"].split()]
    lines += [
        "generate_ram -name %s -word_size %d -num_words %d -w_ports %d -r_ports %d \\"
        % (name, bits, words, w_ports, r_ports),
        "  -storage_cell %s \\" % storage_cell,
        "  -power_net_name VPWR -ground_net_name VGND \\",
        "  -routing_layer {%s} -ver_layer {%s} -hor_layer {%s} \\"
        % (layers["routing_layer"], layers["ver_layer"], layers["hor_layer"]),
        "  -filler_cells {%s} \\" % cfg["FILL_CELLS"],
        "  -tapcell %s -max_tap_dist %s \\" % (cfg["TAP_CELL_NAME"], max_tap_dist),
        "  -write_behavioral_verilog %s_beh.v" % name,
        "write_abstract_lef %s.lef" % name,
        "write_def %s.def" % name,
        "write_db %s.odb" % name,
        "write_verilog %s.v" % name,
        # area and cells, from the database
        "set b [ord::get_db_block]",
        "set dbu [[ord::get_db_tech] getDbUnitsPerMicron]",
        "set die [$b getDieArea]",
        "set ca 0.0; set la 0.0; set n 0; array set cnt {}",
        "foreach i [$b getInsts] {",
        "  set m [$i getMaster]",
        "  set a [expr {double([$m getWidth]) * [$m getHeight] / $dbu / $dbu}]",
        "  set ca [expr {$ca + $a}]",
        "  incr n",
        # fillers and taps fill the die; logic area leaves them out
        "  if {[$m getType] ni {CORE_SPACER CORE_WELLTAP ENDCAP}} {"
        " set la [expr {$la + $a}] }",
        "  if {[info exists cnt([$m getName])]} { incr cnt([$m getName]) }"
        " else { set cnt([$m getName]) 1 }",
        "}",
        "puts \"RAM_DIE [expr {double([$die dx]) / $dbu}] [expr {double([$die dy]) / $dbu}]\"",
        "puts \"RAM_CELLS $n $ca $la\"",
        "foreach k [lsort [array names cnt]] { puts \"RAM_MASTER $k $cnt($k)\" }",
        # timing: ideal clock, inputs/outputs at the clock edge, no parasitics
        "create_clock -name clk -period %g [get_ports clk]" % period_ns,
        "set_input_delay 0 -clock clk [delete_from_list [all_inputs] [get_ports clk]]",
        "set_output_delay 0 -clock clk [all_outputs]",
        "puts \"RAM_READ_BEGIN\"",
        "report_checks -path_delay max -from [get_ports addr_r*] -to [all_outputs]"
        " -fields {} -digits 4",
        "puts \"RAM_READ_END\"",
        "puts \"RAM_WRITE_BEGIN\"",
        "report_checks -path_delay max -from [delete_from_list [all_inputs]"
        " [concat [get_ports clk] [get_ports addr_r*]]] -to [all_registers -data_pins]"
        " -digits 4",
        "puts \"RAM_WRITE_END\"",
        "puts \"RAM_POWER_BEGIN\"",
        "report_power -digits 6",
        "puts \"RAM_POWER_END\"",
        "write_timing_model -library_name %s %s.lib" % (name, name),
    ]
    return "\n".join(lines) + "\n"


def _section(text, tag):
    m = re.search(r"%s_BEGIN(.*?)%s_END" % (tag, tag), text, re.S)
    return m.group(1) if m else ""


def parse_ram_log(text):
    """Area, cells, read access, write setup and leakage from the RAM log."""
    r = {}
    m = re.search(r"^RAM_DIE %s %s" % (_NUM, _NUM), text, re.M)
    if m:
        r["die_um"] = [float(m.group(1)), float(m.group(2))]
        r["die_area_um2"] = float(m.group(1)) * float(m.group(2))
    m = re.search(r"^RAM_CELLS (\d+) %s %s" % (_NUM, _NUM), text, re.M)
    if m:
        r["instances"] = int(m.group(1))
        r["cell_area_um2"] = float(m.group(2))
        r["logic_area_um2"] = float(m.group(3))
    masters = {k: int(v) for k, v in
               re.findall(r"^RAM_MASTER (\S+) (\d+)", text, re.M)}
    if masters:
        r["masters"] = masters
    m = re.search(r"%s\s+data arrival time" % _NUM, _section(text, "RAM_READ"))
    if m:
        r["read_access_ps"] = round(float(m.group(1)) * 1000.0, 1)
    w = _section(text, "RAM_WRITE")
    m = re.search(r"%s\s+data arrival time" % _NUM, w)
    if m:
        r["write_arrival_ps"] = round(float(m.group(1)) * 1000.0, 1)
    # FF: "incr  total  library setup time"; latch: "library setup time  incr"
    m = (re.search(r"%s\s+%s\s+library setup time" % (_NUM, _NUM), w)
         or re.search(r"library setup time\s+%s" % _NUM, w))
    if m:
        r["write_setup_ps"] = round(-float(m.group(1)) * 1000.0, 1)
    m = re.search(r"^Total\s+%s\s+%s\s+%s\s+%s" % ((_NUM,) * 4),
                  _section(text, "RAM_POWER"), re.M)
    if m:
        r["power_default_activity"] = {
            "internal_w": float(m.group(1)), "switching_w": float(m.group(2)),
            "leakage_w": float(m.group(3)), "total_w": float(m.group(4))}
        r["leakage_w"] = float(m.group(3))
    return r


def trim_power_pins(lef_text):
    """Keep only the top-layer shapes of the block's POWER/GROUND pins.

    generate_ram puts a supply stub at every rail end on met1/met2 as well as on
    met3; they are joined only inside the block, so a parent PDN that reaches
    the met3 stubs leaves the others unconnected and PSM's connectivity check
    (Finish) fails. The dropped shapes go to OBS, so nothing routes over them.
    """
    out, pin, moved = [], None, []
    for line in lef_text.splitlines(keepends=True):
        s = line.strip()
        if pin is None and s.startswith("PIN "):
            pin = [line]
            continue
        if pin is not None:
            pin.append(line)
            if s == "END %s" % pin[0].split()[1]:
                body = "".join(pin)
                if "USE POWER" in body or "USE GROUND" in body:
                    pin, dropped = _keep_top_layer(pin)
                    moved += dropped
                out += pin
                pin = None
            continue
        if s == "OBS" and moved:
            out.append(line)
            out += moved
            moved = []
            continue
        out.append(line)
    return "".join(out)


def _keep_top_layer(pin):
    """Split a PIN's PORT shapes into (pin lines on the top layer, OBS lines)."""
    layers, cur = {}, None
    for line in pin:
        s = line.strip()
        if s.startswith("LAYER "):
            cur = s.split()[1]
            layers.setdefault(cur, [])
        elif s.startswith("RECT ") and cur:
            layers[cur].append(line)
        elif s == "END":
            cur = None
    if len(layers) < 2:
        return pin, []
    top = list(layers)[-1] if "met3" not in layers else "met3"
    keep, cur, dropped = [], None, []
    for line in pin:
        s = line.strip()
        if s.startswith("LAYER "):
            cur = s.split()[1]
            if cur != top:
                continue
        elif s.startswith("RECT ") and cur and cur != top:
            continue
        elif s == "END":
            cur = None
        keep.append(line)
    keep = _merge_straps(keep)
    for lay, rects in layers.items():
        if lay != top:
            dropped.append("    LAYER %s ;\n" % lay)
            dropped += rects
    return keep, dropped


def _merge_straps(pin):
    """Join RECTs that share a y range into one rect from the leftmost to the rightmost.

    The met3 stubs at the two block edges are the ends of one met3 strap that
    crosses the block (generate_ram -hor_layer); the abstract only shows the
    ends. As a full-width pin, a parent met4 stripe over the block can drop a via
    on it anywhere.
    """
    rows, first = {}, {}
    for i, line in enumerate(pin):
        f = line.split()
        if f and f[0] == "RECT" and len(f) >= 5:
            x1, y1, x2, y2 = (float(v) for v in f[1:5])
            key = (y1, y2)
            rows.setdefault(key, []).append((x1, x2))
            first.setdefault(key, i)
    out = []
    for i, line in enumerate(pin):
        f = line.split()
        if f and f[0] == "RECT" and len(f) >= 5:
            key = (float(f[2]), float(f[4]))
            if first[key] != i:
                continue
            xs = rows[key]
            ind = line[:len(line) - len(line.lstrip())]
            line = "%sRECT  %g %g %g %g ;\n" % (
                ind, min(x for x, _ in xs), key[0], max(x for _, x in xs), key[1])
        out.append(line)
    return out


async def GenerateRam(ctxt, input) -> TaskDataResult:
    p = input.params
    platform_dir = get_platform_dir(input)
    cfg = parse_platform_config(platform_dir)
    platform = _platform_name(cfg, platform_dir)

    def err(msg):
        return TaskDataResult(status=1, output=[], markers=[TaskMarker(
            severity=SeverityE.Error, msg="GenerateRam: " + msg)])

    if p.storage not in ("ff", "latch"):
        return err("storage must be ff or latch, not %r" % p.storage)
    storage_cell = p.storage_cell or STORAGE_CELLS.get(platform, {}).get(p.storage)
    if not storage_cell:
        return err("no default %s storage cell for platform %s: set storage_cell"
                   % (p.storage, platform))
    layers = {}
    for k in SKY130_LAYERS:
        layers[k] = getattr(p, k) or (SKY130_LAYERS[k] if "sky130" in platform else "")
        if not layers[k]:
            return err("set %s for platform %s" % (k, platform))
    for k in ("LIB_FILES", "TECH_LEF", "SC_LEF", "FILL_CELLS", "TAP_CELL_NAME"):
        if not cfg.get(k):
            return err("platform config.mk has no %s" % k)

    name = p.name or ram_name(p.words, p.bits, p.storage, p.w_ports, p.r_ports)
    period_ns = p.clock_period_ps / 1000.0
    tcl = os.path.join(input.rundir, "generate_ram.tcl")
    with open(tcl, "w") as f:
        f.write(_tcl(cfg, name, p.words, p.bits, p.w_ports, p.r_ports,
                     storage_cell, layers, period_ns, p.max_tap_dist))
    exe = os.environ.get("OPENROAD_EXE") or shutil.which("openroad")
    if not exe:
        return err("openroad not found (OPENROAD_EXE or PATH)")
    log = "generate_ram.log"
    status = await ctxt.exec([exe, "-no_splash", "-no_init", "-exit", tcl],
                             logfile=log, cwd=input.rundir)
    log_path = os.path.join(input.rundir, log)
    markers = parse_log(log_path) if os.path.isfile(log_path) else []
    if status:
        return TaskDataResult(status=status, output=[], markers=markers)

    with open(log_path) as f:
        res = {"name": name, "platform": platform, "words": p.words, "bits": p.bits,
               "w_ports": p.w_ports, "r_ports": p.r_ports, "read": "asynchronous",
               "storage": p.storage, "storage_cell": storage_cell,
               "layers": layers, "clock_period_ps": p.clock_period_ps,
               "liberty": cfg["LIB_FILES"].split(), "parasitics": "none"}
        res.update(parse_ram_log(f.read()))
    if "die_area_um2" in res:
        res["die_area_per_bit_um2"] = res["die_area_um2"] / (p.words * p.bits)
    if "logic_area_um2" in res:
        res["logic_area_per_bit_um2"] = res["logic_area_um2"] / (p.words * p.bits)
    res["storage_cells"] = res.get("masters", {}).get(storage_cell, 0)
    res["tools"] = {"openroad": _version([exe, "-version"])}
    files = ["%s.%s" % (name, x) for x in ("lef", "lib", "v", "def", "odb")]
    lef = os.path.join(input.rundir, "%s.lef" % name)
    if os.path.isfile(lef):
        with open(lef) as f:
            text = trim_power_pins(f.read())
        with open(lef, "w") as f:
            f.write(text)
    missing = [x for x in files + ["%s_beh.v" % name]
               if not os.path.isfile(os.path.join(input.rundir, x))]
    if missing or "die_area_um2" not in res:
        markers.append(TaskMarker(severity=SeverityE.Error,
                                  msg="GenerateRam: missing outputs %s" % (missing or "area")))
        status = 1
    with open(os.path.join(input.rundir, "ram.json"), "w") as f:
        json.dump(res, f, indent=2)
    out = [FileSet(src=input.name, filetype="orfsMacro", basedir=input.rundir,
                   files=["%s.lef" % name, "%s.lib" % name]),
           FileSet(src=input.name, filetype="verilogSimModel", basedir=input.rundir,
                   files=["%s_beh.v" % name]),
           FileSet(src=input.name, filetype="orfsRam", basedir=input.rundir,
                   files=["ram.json"])]
    return TaskDataResult(status=status, output=out, changed=True, markers=markers)
