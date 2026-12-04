"""
Copies the sky130hd platform directory from the OpenROAD-flow-scripts submodule
into src/dv_flow/liborfs_sky130hd/share/sky130hd/ at build/sdist time.

If the submodule is absent (e.g. installing from PyPI), the copy is skipped;
the bundled share/ directory must have been included in the sdist.
"""
from __future__ import annotations
import os
import re
import shutil
import sys
from pathlib import Path
from setuptools.command.build_py import build_py as _build_py
from setuptools.command.sdist import sdist as _sdist


def _project_root() -> Path:
    p = Path(__file__).resolve().parent
    while p != p.parent:
        if (p / "pyproject.toml").exists():
            return p
        p = p.parent
    return Path(__file__).resolve().parents[1]


def _orfs_platform(name: str) -> Path:
    """Find ORFS's flow/platforms/<name>: $ORFS_ROOT, then an
    OpenROAD-flow-scripts checkout next to this package, next to the
    liborfs repo, or next to the repo in an ivpm packages/ directory."""
    cands = []
    if os.environ.get("ORFS_ROOT"):
        cands.append(Path(os.environ["ORFS_ROOT"]))
    cands += [p / "OpenROAD-flow-scripts" for p in ROOT.parents[:3]]
    for c in cands:
        d = c / "flow" / "platforms" / name
        if d.is_dir():
            return d
    return cands[0] / "flow" / "platforms" / name


ROOT = _project_root()
SRC  = _orfs_platform("sky130hd")
DST  = ROOT / "src" / "dv_flow" / "liborfs_sky130hd" / "share" / "sky130hd"
RAM_SRC = _orfs_platform("sky130ram")
RAM_DST = DST.parent / "sky130ram"


# Supply pads this close to a macro edge are dropped (64x256: 3 straddle it; 80x64: pads 2 um in).
EDGE_UM = 2.5


def _supply_rects(lef: str, pin: str) -> list:
    m = re.search(r"^\s*PIN %s\b.*?^\s*END %s\b" % (pin, pin), lef, re.S | re.M)
    if m is None:
        return []
    return [(m.start() + l.start(), m.start() + l.end(), tuple(float(v) for v in l.group(1).split()))
            for l in re.finditer(r"^\s*RECT\s+([-\d.\s]+?)\s*;[^\n]*\n", m.group(0), re.M)]


def _drop_shorted_supply_pads(lef: str) -> str:
    """Remove vdd/gnd pin rects that overlap a rect of the other supply or
    cross the macro outline.

    The sky130ram LEFs carry pairs of overlapping vdd/gnd met3 pads (132 in
    the 44x64 macro); OpenROAD's power-grid check reports them as VDD-VSS shorts.
    """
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
    for start, end in sorted(drop, reverse=True):
        lef = lef[:start] + lef[end:]
    return lef


def _copy_sram_macros() -> None:
    """Copy the pre-built OpenRAM macros (sky130ram/<name>/<name>.{lef,lib,gds,v})."""
    if not RAM_SRC.is_dir():
        print(f"[build_platform] SKIP: {RAM_SRC} not found")
        return
    if RAM_DST.exists():
        shutil.rmtree(RAM_DST)
    for d in sorted(RAM_SRC.iterdir()):
        if not (d / f"{d.name}.lef").is_file():
            continue
        (RAM_DST / d.name).mkdir(parents=True)
        for f in d.iterdir():
            if f.suffix == ".lef":
                (RAM_DST / d.name / f.name).write_text(_drop_shorted_supply_pads(f.read_text()))
            elif f.suffix in (".lib", ".gds", ".v"):
                shutil.copyfile(f, RAM_DST / d.name / f.name)
    print(f"[build_platform] Copied sky130ram macros ({_dir_size_mb(RAM_DST):.1f} MB) → {RAM_DST}")


def _copy_platform() -> None:
    if not SRC.is_dir():
        print(f"[build_platform] SKIP: {SRC} not found")
        return
    if DST.exists():
        # Make all entries writable before removal (source may be read-only from git)
        DST.chmod(0o755)
        for f in DST.rglob("*"):
            if f.is_file():
                f.chmod(0o644)
            elif f.is_dir():
                f.chmod(0o755)
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST)
    # Ensure files are writable (source may be read-only from git)
    for f in DST.rglob("*"):
        if f.is_file():
            f.chmod(0o644)
    print(f"[build_platform] Copied sky130hd platform ({_dir_size_mb(DST):.1f} MB) → {DST}")
    _copy_sram_macros()


def _dir_size_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6


class BuildPy(_build_py):
    def run(self):
        _copy_platform()
        super().run()


class Sdist(_sdist):
    def run(self):
        _copy_platform()
        super().run()


__all__ = ["BuildPy", "Sdist"]


if __name__ == "__main__":
    # Editable installs don't run build_py: `python build_platform.py`
    # populates share/ in place.
    _copy_platform()
    sys.exit(0 if DST.is_dir() else 1)
