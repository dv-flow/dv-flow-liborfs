import importlib.util
import json
import os
import shutil
import subprocess
import sys
import pytest

from .test_gcd import _tools_available


_SKIP = pytest.mark.skipif(
    not _tools_available()
    or importlib.util.find_spec('dv_flow.liborfs_sky130hd') is None,
    reason="needs openroad/yosys and dv-flow-liborfs-sky130hd"
)

_GCD_DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'gcd_sky130hd')


@_SKIP
def test_gcd_sky130hd_finish(tmpdir):
    """Run GCD on sky130hd through Finish; sanity-check the final metrics."""
    shutil.copytree(os.path.abspath(_GCD_DATA_DIR), str(tmpdir), dirs_exist_ok=True)

    cmd = [sys.executable, '-m', 'dv_flow.mgr', 'run', 'finish']
    result = subprocess.run(cmd, cwd=str(tmpdir))
    assert result.returncode == 0, "dfm run finish exited with non-zero status"

    metrics_file = os.path.join(
        str(tmpdir), 'rundir', 'gcd_sky130hd.finish', 'logs', '6_report.json')
    assert os.path.isfile(metrics_file), \
        "Expected metrics file not found: %s" % metrics_file
    with open(metrics_file) as f:
        metrics = json.load(f)
    # ORFS's own sky130hd gcd: ~500 standard cells, area <= 5056 um^2
    cells = metrics['finish__design__instance__count__stdcell']
    assert 300 < cells < 800, cells
    assert metrics['finish__design__instance__area'] <= 5056
