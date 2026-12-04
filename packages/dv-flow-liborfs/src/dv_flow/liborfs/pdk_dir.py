"""Locate PDK platform data installed by ivpm.

The edapack openroad-bin release ships one ``openroad-pdk-<pdk>.tar.gz`` per
PDK next to the openroad binary. ivpm installs it as
``$IVPM_PACKAGES/openroad-pdk-<pdk>`` (the archive's top directory is
stripped), so sky130hd is ``.../openroad-pdk-sky130/sky130hd`` and nangate45
is ``.../openroad-pdk-nangate45``.

A platform task takes a ``pdk_dir`` parameter whose default is
``${{ env.IVPM_PACKAGES }}/openroad-pdk-<pdk>``; this helper applies the same
default when the parameter is empty (dfm run outside an ivpm environment,
or a Python caller) and gives a single error message when it is missing.
"""
import os


def resolve_pdk_dir(pdk_dir: str, package: str) -> str:
    """Return the openroad-pdk-<pdk> directory, or raise FileNotFoundError.

    ``pdk_dir`` is the task parameter (may be empty); ``package`` is the ivpm
    package name, e.g. ``openroad-pdk-sky130``.
    """
    d = (pdk_dir or "").strip()
    if not d:
        pkgs = os.environ.get("IVPM_PACKAGES", "")
        if not pkgs:
            raise FileNotFoundError(
                f"{package}: pdk_dir is empty and IVPM_PACKAGES is not set. "
                f"Add {package} (src: gh-rls, file: {package}.tar.gz, from "
                "https://github.com/EDAPack/openroad-bin) to ivpm.yaml and run "
                "`ivpm update`, or pass pdk_dir to the Platform task."
            )
        d = os.path.join(pkgs, package)
    if not os.path.isdir(d):
        raise FileNotFoundError(
            f"{package}: PDK directory {d} not found. Add {package} to "
            "ivpm.yaml (release asset of https://github.com/EDAPack/openroad-bin) "
            "and run `ivpm update`."
        )
    return d
