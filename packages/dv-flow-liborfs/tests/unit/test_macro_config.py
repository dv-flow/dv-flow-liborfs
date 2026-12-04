import os

from dv_flow.liborfs.orfs_util import DesignConfigData, build_env, get_scripts_dir


def _env(tmp_path, cfg):
    plat = tmp_path / "plat"
    plat.mkdir()
    (plat / "config.mk").write_text(
        "export LIB_FILES = /p/std.lib\n"
        "export GDS_FILES = /p/std.gds\n"
        "export TAPCELL_TCL = /p/tapcell.tcl\n")
    return build_env(str(plat), cfg, {}, str(tmp_path / "run"), get_scripts_dir(""))


def test_macro_files_reach_env(tmp_path):
    cfg = DesignConfigData(
        design_name="top",
        additional_lefs=["/m/a.lef", "/m/b.lef"],
        additional_libs=["/m/a.lib"],
        additional_gds=["/m/a.gds"],
        pdn_tcl="/m/sram_pdn.tcl",
        tapcell_tcl="/m/sram_tapcell.tcl",
        gds_allow_empty="ram64x32_.*")
    env = _env(tmp_path, cfg)
    assert env["ADDITIONAL_LEFS"] == "/m/a.lef /m/b.lef"
    assert env["ADDITIONAL_LIBS"] == "/m/a.lib"
    assert env["LIB_FILES"].split() == ["/p/std.lib", "/m/a.lib"]
    assert env["GDS_FILES"].split() == ["/p/std.gds", "/m/a.gds"]
    assert env["PDN_TCL"] == "/m/sram_pdn.tcl"
    assert env["TAPCELL_TCL"] == "/m/sram_tapcell.tcl"
    assert env["GDS_ALLOW_EMPTY"] == "ram64x32_.*"


def test_no_macro_keeps_platform(tmp_path):
    env = _env(tmp_path, DesignConfigData(design_name="top"))
    assert "ADDITIONAL_LEFS" not in env or not env["ADDITIONAL_LEFS"]
    assert env["LIB_FILES"] == "/p/std.lib"
    assert env["TAPCELL_TCL"] == "/p/tapcell.tcl"
    assert "GDS_ALLOW_EMPTY" not in env
