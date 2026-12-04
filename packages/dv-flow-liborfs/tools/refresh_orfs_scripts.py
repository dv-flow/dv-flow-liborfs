"""
Refresh the ORFS TCL/Python scripts bundled under
src/dv_flow/liborfs/share/{scripts,util,platforms/common} from an
OpenROAD-flow-scripts checkout:

    python tools/refresh_orfs_scripts.py --orfs /path/to/OpenROAD-flow-scripts

The bundled copies are tracked in git and are what an installed
dv-flow-liborfs runs; the repository does not depend on an ORFS checkout
(PDK data comes from the edapack openroad-bin release, see ivpm.yaml). Some
bundled scripts carry local fixes (e.g. synth_preamble.tcl's read_slang
guard and SYNTH_SLANG_ARGS handling), so review `git diff` after a refresh
before committing it.
"""
from __future__ import annotations
import argparse
import os
import shutil
import sys
from pathlib import Path


def _project_root() -> Path:
    p = Path(__file__).resolve().parent
    while p != p.parent:
        if (p / "pyproject.toml").exists():
            return p
        p = p.parent
    return Path(__file__).resolve().parents[1]


ROOT = _project_root()
# Source: set by main() from --orfs / $ORFS_ROOT
FLOW_SRC = SCRIPTS_SRC = UTIL_SRC = COMMON_SRC = None
# Destination: bundled inside the installed package
SHARE_DST   = ROOT / "src" / "dv_flow" / "liborfs" / "share"
SCRIPTS_DST = SHARE_DST / "scripts"
UTIL_DST    = SHARE_DST / "util"
COMMON_DST  = SHARE_DST / "platforms" / "common"

COPY_EXTS  = {".tcl", ".sh", ".py", ".yaml", ".v", ".script"}
UTIL_FILES = ["genElapsedTime.py", "genMetrics.py", "def2stream.py"]


def _copy_scripts() -> None:
    if not SCRIPTS_SRC.is_dir():
        sys.exit(f"[refresh_orfs_scripts] {SCRIPTS_SRC} not found")
    SCRIPTS_DST.mkdir(parents=True, exist_ok=True)
    count = 0
    for f in SCRIPTS_SRC.iterdir():
        if f.is_file() and f.suffix in COPY_EXTS:
            dst = SCRIPTS_DST / f.name
            if dst.exists():
                dst.chmod(0o755)
            shutil.copy2(f, dst)
            # Make scripts executable; others read-only for user
            dst.chmod(0o755 if f.suffix in {".sh", ".py"} else 0o644)
            count += 1
    print(f"[refresh_orfs_scripts] Copied {count} scripts → {SCRIPTS_DST}")

    UTIL_DST.mkdir(parents=True, exist_ok=True)
    for name in UTIL_FILES:
        src = UTIL_SRC / name
        if src.is_file():
            dst = UTIL_DST / name
            if dst.exists():
                dst.chmod(0o644)
            shutil.copy2(src, dst)
            dst.chmod(0o644)
    print(f"[refresh_orfs_scripts] Copied util files → {UTIL_DST}")

    # Copy platforms/common/ (e.g. lcu_kogge_stone.v for Yosys)
    if COMMON_SRC.is_dir():
        COMMON_DST.mkdir(parents=True, exist_ok=True)
        for f in COMMON_SRC.iterdir():
            if f.is_file():
                dst = COMMON_DST / f.name
                if dst.exists():
                    dst.chmod(0o644)
                shutil.copy2(f, dst)
                dst.chmod(0o644)
        print(f"[refresh_orfs_scripts] Copied platforms/common → {COMMON_DST}")


def main(argv=None) -> int:
    global FLOW_SRC, SCRIPTS_SRC, UTIL_SRC, COMMON_SRC
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--orfs", default=os.environ.get("ORFS_ROOT"),
                    help="OpenROAD-flow-scripts checkout (default: $ORFS_ROOT)")
    args = ap.parse_args(argv)
    if not args.orfs:
        ap.error("--orfs (or $ORFS_ROOT) is required")
    FLOW_SRC    = Path(args.orfs) / "flow"
    SCRIPTS_SRC = FLOW_SRC / "scripts"
    UTIL_SRC    = FLOW_SRC / "util"
    COMMON_SRC  = FLOW_SRC / "platforms" / "common"
    _copy_scripts()
    return 0


if __name__ == "__main__":
    sys.exit(main())
