import os
from dv_flow.mgr import FileSet, TaskDataResult

_SHARE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "share")


async def SramMacro(ctxt, input) -> TaskDataResult:
    """One pre-built OpenRAM macro (ORFS flow/platforms/sky130ram) as an
    orfsMacro FileSet (lef, lib, gds, PDN script) plus its behavioral model
    as a verilogSimModel FileSet (for benches, not for synthesis)."""
    name = input.params.macro
    d = os.path.join(_SHARE, "sky130ram", name)
    if not os.path.isdir(d):
        have = sorted(os.listdir(os.path.join(_SHARE, "sky130ram"))) \
            if os.path.isdir(os.path.join(_SHARE, "sky130ram")) else []
        ctxt.error(f"sky130ram macro '{name}' not found in {d}; have: {have}")
        return TaskDataResult(status=1, output=[], markers=[])
    files = sorted(f for f in os.listdir(d) if f.endswith((".lef", ".lib", ".gds")))
    pdn = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sram_pdn.tcl")
    out = [FileSet(src=input.name, filetype="orfsMacro", basedir=d, files=files),
           FileSet(src=input.name, filetype="orfsMacro",
                   basedir=os.path.dirname(pdn),
                   files=[os.path.basename(pdn), "sram_tapcell.tcl"]),
           FileSet(src=input.name, filetype="verilogSimModel", basedir=d,
                   files=[f"{name}.v"])]
    return TaskDataResult(output=out, status=0, changed=False)
