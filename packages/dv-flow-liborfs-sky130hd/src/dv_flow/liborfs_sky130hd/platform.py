import os
from dv_flow.mgr import FileSet, TaskDataResult
from dv_flow.liborfs.pdk_dir import resolve_pdk_dir

PDK_PACKAGE = "openroad-pdk-sky130"


async def Platform(ctxt, input) -> TaskDataResult:
    """Emit the sky130hd platform directory from the ivpm-installed
    openroad-pdk-sky130 release package (default
    $IVPM_PACKAGES/openroad-pdk-sky130/sky130hd)."""
    try:
        pdk_dir = resolve_pdk_dir(input.params.pdk_dir, PDK_PACKAGE)
    except FileNotFoundError as e:
        ctxt.error(str(e))
        return TaskDataResult(status=1, output=[], markers=[])

    platform_dir = os.path.join(pdk_dir, "sky130hd")
    if not os.path.isdir(platform_dir):
        ctxt.error(f"sky130hd platform directory not found at {platform_dir}")
        return TaskDataResult(status=1, output=[], markers=[])

    fs = FileSet(
        src=input.name,
        filetype="orfsOpenRoadPlatform",
        basedir=platform_dir,
        files=[],
    )
    return TaskDataResult(output=[fs], status=0, changed=False)
