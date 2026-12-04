"""Repair the sky130ram OpenRAM macro LEFs.

The LEFs ORFS ships carry pairs of overlapping vdd/gnd met3 pads (132 in the
44x64 macro) and pads that straddle the macro outline; OpenROAD's power-grid
check reports them as VDD-VSS shorts. The edapack openroad-bin release
cleans them when it packages openroad-pdk-sky130.tar.gz
(scripts/clean_sky130ram_lef.py there is this same code). SramMacro keeps
this copy so a release that predates the cleanup still works: it writes a
cleaned LEF into the run directory when the installed one is dirty.
"""
import re

# Supply pads this close to a macro edge are dropped (64x256: 3 straddle it;
# 80x64: pads 2 um in).
EDGE_UM = 2.5


def _supply_rects(lef: str, pin: str) -> list:
    m = re.search(r"^\s*PIN %s\b.*?^\s*END %s\b" % (pin, pin), lef, re.S | re.M)
    if m is None:
        return []
    return [(m.start() + l.start(), m.start() + l.end(),
             tuple(float(v) for v in l.group(1).split()))
            for l in re.finditer(r"^\s*RECT\s+([-\d.\s]+?)\s*;[^\n]*\n", m.group(0), re.M)]


def shorted_supply_pads(lef: str) -> set:
    """(start, end) spans of the RECT lines that drop_shorted_supply_pads removes."""
    vdd, gnd = _supply_rects(lef, "vdd"), _supply_rects(lef, "gnd")

    def hit(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    drop = set()
    # Pads within EDGE_UM of the outline (some straddle it): when no macro-grid
    # met4 stripe lands on one, pdngen extends it across the halo to a core met4
    # stripe, crossing the other supply's via stacks (64x256, 80x64 macros).
    size = re.search(r"^\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", lef, re.M)
    if size is not None:
        w, h = float(size.group(1)), float(size.group(2))
        for r in vdd + gnd:
            x0, y0, x1, y1 = r[2]
            if (min(x0, x1) < EDGE_UM or min(y0, y1) < EDGE_UM
                    or max(x0, x1) > w - EDGE_UM or max(y0, y1) > h - EDGE_UM):
                drop.add(r[:2])
    for v in vdd:
        for g in gnd:
            if hit(v[2], g[2]):
                drop.add(v[:2])
                drop.add(g[:2])
    return drop


def drop_shorted_supply_pads(lef: str) -> str:
    """Remove vdd/gnd pin rects that overlap a rect of the other supply or
    cross the macro outline."""
    for start, end in sorted(shorted_supply_pads(lef), reverse=True):
        lef = lef[:start] + lef[end:]
    return lef
