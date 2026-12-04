import os
from dv_flow.mgr import FileSet, TaskDataResult
from dv_flow.liborfs.pdk_dir import resolve_pdk_dir
from .lef_clean import drop_shorted_supply_pads, shorted_supply_pads
from .platform import PDK_PACKAGE

_HERE = os.path.dirname(os.path.abspath(__file__))


async def SramMacro(ctxt, input) -> TaskDataResult:
    """One pre-built OpenRAM macro (openroad-pdk-sky130/sky130ram/<name>) as
    an orfsMacro FileSet (lef, lib, gds, PDN script) plus its behavioral
    model as a verilogSimModel FileSet (for benches, not for synthesis)."""
    name = input.params.macro
    try:
        ram_dir = os.path.join(resolve_pdk_dir(input.params.pdk_dir, PDK_PACKAGE),
                               "sky130ram")
    except FileNotFoundError as e:
        ctxt.error(str(e))
        return TaskDataResult(status=1, output=[], markers=[])
    d = os.path.join(ram_dir, name)
    if not os.path.isdir(d):
        have = sorted(n for n in os.listdir(ram_dir)
                      if os.path.isdir(os.path.join(ram_dir, n, ""))
                      and n.startswith("sky130_sram")) if os.path.isdir(ram_dir) else []
        ctxt.error(f"sky130ram macro '{name}' not found in {d}; have: {have}")
        return TaskDataResult(status=1, output=[], markers=[])

    files = sorted(f for f in os.listdir(d) if f.endswith((".lef", ".lib", ".gds")))
    out = []
    # A release that predates the LEF cleanup (see lef_clean.py) still has the
    # shorted supply pads: clean into the rundir and point the FileSet there.
    lef_name = f"{name}.lef"
    lef_text = open(os.path.join(d, lef_name)).read()
    if lef_name in files and shorted_supply_pads(lef_text):
        os.makedirs(input.rundir, exist_ok=True)
        with open(os.path.join(input.rundir, lef_name), "w") as fp:
            fp.write(drop_shorted_supply_pads(lef_text))
        ctxt.info(f"{lef_name}: installed PDK release has shorted vdd/gnd pads; "
                  "using a cleaned copy from the rundir")
        files.remove(lef_name)
        out.append(FileSet(src=input.name, filetype="orfsMacro",
                           basedir=input.rundir, files=[lef_name]))

    pdn = os.path.join(_HERE, "sram_pdn.tcl")
    out += [FileSet(src=input.name, filetype="orfsMacro", basedir=d, files=files),
            FileSet(src=input.name, filetype="orfsMacro",
                    basedir=os.path.dirname(pdn),
                    files=[os.path.basename(pdn), "sram_tapcell.tcl"]),
            FileSet(src=input.name, filetype="verilogSimModel", basedir=d,
                    files=[f"{name}.v"])]
    return TaskDataResult(output=out, status=0, changed=False)
