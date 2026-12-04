#!/usr/bin/env python3
"""Collect the memory crossover rows into memx.csv / memx.json / memx.md.

usage: python table.py [WxB ...]   (default: gen.GRID)

Reads, per size and kind (ff / gff / glatch / sram):
  rundir/<pkg>.finish-<kind>-<WxB>/logs/6_report.json   area, die, setup slack
  rundir/<pkg>.power-<kind>-<WxB>/power.json            power from the bench VCD
  rundir/<pkg>.ram-<g>-<WxB>/ram.json                   generate_ram block metrics
  rundir/<pkg>.synth-report-<kind>-<WxB>/qor.json       tier A fallback (post-synthesis)
A row whose stage did not run keeps empty cells and says why in `status`.
"""
import csv
import json
import os
import sys

import gen

RUN = os.path.join(gen.HERE, "rundir")
SRAM_NOTE = "uncalibrated generator .lib"


def load(task, *path):
    p = os.path.join(RUN, "%s.%s" % (gen.PKG, task), *path)
    if os.path.isfile(p):
        with open(p) as f:
            return json.load(f)
    return None


# Failures seen in the M3c run, by row (status text when a row has no Finish).
KNOWN = {
    "sram-16x64": "PSM-0069 VDD/VSS met3 short next to the 80x64 macro (PDN)",
    "sram-64x64": "PSM-0069 VDD/VSS met3 short next to the 80x64 macro (PDN)",
    "sram-256x8": "PSM-0069 VDD/VSS met3 short next to the 64x256 macro (PDN)",
    "sram-256x32": "PSM-0069 VDD/VSS met3 short next to the 64x256 macro (PDN)",
    "sram-256x64": "PSM-0069 VDD/VSS met3 short next to the 64x256 macro (PDN)",
    "gff-1024x8": "Place RSZ-0090: RAM we pin 1.74 pF; block metrics from ram.json only",
    "gff-1024x32": "Place RSZ-0090: RAM we pin load too high; block metrics from ram.json only",
    "glatch-1024x8": "Place RSZ-0090: RAM we pin load too high; block metrics from ram.json only",
    "glatch-1024x32": "Place RSZ-0090: RAM we pin load too high; block metrics from ram.json only",
}


def rnd(v, n=1):
    return None if v is None else round(v, n)


def row(sz, kind):
    words, bits = (int(x) for x in sz.split("x"))
    r = {"size": sz, "words": words, "bits": bits, "kind": kind, "status": "ok", "note": ""}
    if kind == "sram":
        m = gen.sram_for(words, bits)
        if m is None:
            return None
        r["macro"] = m[0]
        r["unused_bits"] = m[1] * m[2] - words * bits
        r["note"] = "SRAM timing/power: " + SRAM_NOTE
    fin = load("finish-%s-%s" % (kind, sz), "logs", "6_report.json")
    if fin is not None and "finish__design__instance__area" not in fin:
        r["status"] = "finish failed: " + KNOWN.get("%s-%s" % (kind, sz), "6_report incomplete")
        fin = None
        r["macro_um2"] = rnd(m[3] * m[4]) if kind == "sram" else None
    if fin is not None:
        r["inst_um2"] = rnd(fin.get("finish__design__instance__area"))
        r["macro_um2"] = rnd(fin.get("finish__design__instance__area__macros"))
        r["stdcell_um2"] = rnd(fin.get("finish__design__instance__area__stdcell"))
        r["die_um2"] = rnd(fin.get("finish__design__die__area"))
        r["wns_ns"] = rnd(fin.get("finish__timing__setup__ws"), 3)
        r["inst_um2_per_bit"] = rnd(r["inst_um2"] / (words * bits), 2)
    else:
        q = load("synth-report-%s-%s" % (kind, sz), "qor.json")
        if q is not None:
            r["status"] = "tier A (post-synthesis only)"
            r["synth_area_um2"] = rnd(q.get("cell_area_um2"))
            r["synth_ff"] = q.get("ff_count")
            r["synth_area_um2_per_bit"] = rnd(r["synth_area_um2"] / (words * bits), 2)
        elif r["status"] == "ok":
            r["status"] = KNOWN.get("%s-%s" % (kind, sz), "finish missing")
    pw = load("power-%s-%s" % (kind, sz), "power.json")
    if pw is not None:
        r["vcd_total_mw"] = rnd(pw["total_w"] * 1e3, 4)
        r["vcd_macro_mw"] = rnd(pw["groups"]["macro"]["total_w"] * 1e3, 4)
        r["vcd_leak_uw"] = rnd(pw["leakage_w"] * 1e6, 4)
        r["vcd_pins"] = pw.get("activity", {}).get("pins_vcd")
    elif r["status"] == "ok":
        r["status"] = "power missing"
    if kind in ("gff", "glatch"):
        g = load("ram-%s-%s" % (kind, sz), "ram.json")
        if g is not None:
            r["ram_block_um2"] = rnd(g["die_area_um2"])
            r["ram_read_ps"] = rnd(g.get("read_access_ps"))
            r["ram_leak_uw"] = rnd(g["leakage_w"] * 1e6, 4)
            r["ram_default_mw"] = rnd(g["power_default_activity"]["total_w"] * 1e3, 4)
            r["note"] = ("gen-ram macro has no power in the VCD run (vcd_macro_mw = 0); "
                         "ram_default_mw: default activity, generate_ram")
    return r


COLS = ["size", "words", "bits", "kind", "status", "inst_um2", "inst_um2_per_bit", "macro_um2",
        "stdcell_um2", "die_um2", "wns_ns", "vcd_total_mw", "vcd_macro_mw", "vcd_leak_uw",
        "vcd_pins", "ram_block_um2", "ram_read_ps", "ram_leak_uw", "ram_default_mw",
        "macro", "unused_bits", "synth_area_um2", "synth_area_um2_per_bit", "synth_ff", "note"]
MD = ["size", "kind", "inst_um2", "inst_um2_per_bit", "macro_um2", "die_um2", "wns_ns",
      "vcd_total_mw", "ram_block_um2", "ram_default_mw", "synth_area_um2", "status"]


def main(argv):
    rows = [r for sz in (argv or gen.GRID) for k in gen.KINDS for r in [row(sz, k)] if r]
    with open(os.path.join(gen.HERE, "memx.json"), "w") as f:
        json.dump({"period_ps": gen.PERIOD_PS, "sram_label": SRAM_NOTE, "rows": rows}, f, indent=1)
    with open(os.path.join(gen.HERE, "memx.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    lines = ["| " + " | ".join(MD) + " |", "|" + "---|" * len(MD)]
    for r in rows:
        lines.append("| " + " | ".join("" if r.get(c) is None else str(r.get(c)) for c in MD) + " |")
    lines.append("")
    lines.append("sram rows: timing/power from the %s; area as measured." % SRAM_NOTE)
    lines.append("gff/glatch: vcd_total_mw excludes the RAM block (no power in its .lib view); "
                 "ram_default_mw is the block at default activity (generate_ram).")
    with open(os.path.join(gen.HERE, "memx.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1:])
