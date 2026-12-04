import os
from dv_flow.mgr import FileSet, TaskDataResult
from dv_flow.liborfs.pdk_dir import resolve_pdk_dir

PDK_PACKAGE = "openroad-pdk-nangate45"


async def Platform(ctxt, input) -> TaskDataResult:
    """Emit the nangate45 platform directory from the ivpm-installed
    openroad-pdk-nangate45 release package (default
    $IVPM_PACKAGES/openroad-pdk-nangate45)."""
    try:
        platform_dir = resolve_pdk_dir(input.params.pdk_dir, PDK_PACKAGE)
    except FileNotFoundError as e:
        ctxt.error(str(e))
        return TaskDataResult(status=1, output=[], markers=[])

    if not os.path.isfile(os.path.join(platform_dir, "config.mk")):
        ctxt.error(f"{platform_dir} does not look like the nangate45 platform "
                   "(no config.mk)")
        return TaskDataResult(status=1, output=[], markers=[])

    fs = FileSet(
        src=input.name,
        filetype="orfsOpenRoadPlatform",
        basedir=platform_dir,
        files=[],
    )
    return TaskDataResult(output=[fs], status=0, changed=False)
