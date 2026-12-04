"""orfs.Compare: several rows' qor.json / power.json -> one table and curve.

Inputs are FileSets of filetype `orfsQoR` (SynthReport) and `orfsPower`
(Power). A row is one design at one clock target; QoR and power for the same
(name, clock_target_ps) are merged. Per-row metadata comes from the `rows`
param, a list of maps keyed by the producing task's name:

    rows:
    - {task: ref-report, name: ref, role: reference, cycles_per_block: 17}
    - {task: rpc1-report, name: rpc1, cycles_per_block: 17, source_lines: 120}

`task` matches the FileSet src in full or its last dotted part. Rows not
listed are variants named after their design. Variants are compared with the
reference row at the same clock target (else the nearest one); deltas under
`noise_pct` are marked as noise. Rows whose fixed settings or tool versions
differ from the reference's are flagged.

Writes compare.json, compare.md and compare.csv (the curve: area, achieved
period, power per row and clock). Field names are back-end neutral.
"""
import csv
import io
import json
import os
from dv_flow.mgr import TaskDataResult, FileSet, TaskMarker, SeverityE

# (output field, input field) taken from qor.json / power.json
_QOR_FIELDS = (("area_um2", "cell_area_um2"), ("cells", "cell_count"),
               ("ffs", "ff_count"), ("wns_ps", "wns_ps"),
               ("achieved_period_ps", "achieved_period_ps"))
_POWER_FIELDS = (("power_total_w", "total_w"), ("power_internal_w", "internal_w"),
                 ("power_switching_w", "switching_w"),
                 ("power_leakage_w", "leakage_w"))
_DELTA_FIELDS = ("area_um2", "ffs", "achieved_period_ps", "area_time",
                 "power_total_w")
_CSV_FIELDS = ("name", "role", "clock_target_ps", "achieved_period_ps", "fmax_mhz",
               "area_um2", "cells", "ffs", "cycles_per_block",
               "throughput_mblk_s", "area_time", "power_total_w",
               "power_leakage_w")


def _meta_for(src, rows):
    for r in rows or []:
        t = r.get("task", "")
        if t and (src == t or src.split(".")[-1] == t):
            return r
    return {}


def _fixed(kind, d):
    """Settings that must match between rows (sky130-plan §2)."""
    f = {"platform": d.get("platform"), "tools": d.get("tools", {})}
    if kind == "qor":
        f["liberty"] = d.get("liberty")
        # the ABC period follows the clock target, which rows may vary
        f["settings"] = {k: v for k, v in (d.get("settings") or {}).items()
                         if k != "abc_clock_period_ps"}
    else:
        f["parasitics"] = d.get("parasitics")
        f["stage"] = d.get("stage")
        f["activity"] = (d.get("activity") or {}).get("source")
    return f


def merge_rows(items, rows=None):
    """items: [(src, kind, data)] with kind 'qor' or 'power' -> row list."""
    out = {}
    for src, kind, d in items:
        meta = _meta_for(src, rows)
        name = meta.get("name") or d.get("design") or src
        key = (name, d.get("clock_target_ps"))
        r = out.setdefault(key, {"name": name, "role": meta.get("role", "variant"),
                                 "design": d.get("design"),
                                 "clock_target_ps": d.get("clock_target_ps"),
                                 "sources": {}, "fixed": {}})
        for k in ("cycles_per_block", "source_lines"):
            if k in meta:
                r[k] = meta[k]
        if meta.get("role"):
            r["role"] = meta["role"]
        r["sources"][kind] = src
        r["fixed"][kind] = _fixed(kind, d)
        for o, i in (_QOR_FIELDS if kind == "qor" else _POWER_FIELDS):
            if i in d:
                r[o] = d[i]
        if kind == "power":
            r["power_activity"] = (d.get("activity") or {}).get("source")
    for r in out.values():
        p = r.get("achieved_period_ps")
        if p:
            r["fmax_mhz"] = round(1e6 / p, 1)
            cpb = r.get("cycles_per_block")
            if cpb:
                ns_blk = p * cpb / 1000.0
                r["throughput_mblk_s"] = round(1e3 / ns_blk, 2)
                if "area_um2" in r:
                    r["area_time"] = round(r["area_um2"] * ns_blk, 1)
    return sorted(out.values(), key=lambda r: (r["role"] != "reference", r["name"],
                                               r["clock_target_ps"] or 0))


def _nearest_ref(r, refs):
    same = [x for x in refs if x["clock_target_ps"] == r["clock_target_ps"]]
    if same:
        return same[0]
    if not refs:
        return None
    return min(refs, key=lambda x: abs((x["clock_target_ps"] or 0)
                                       - (r["clock_target_ps"] or 0)))


def compare(rows, noise_pct=5.0):
    """Add deltas vs the reference and fixed-setting flags; return the doc."""
    refs = [r for r in rows if r["role"] == "reference"]
    base = refs[0]["fixed"] if refs else (rows[0]["fixed"] if rows else {})
    for r in rows:
        r["flags"] = ["%s %s differs from %s" % (kind, k,
                                                  "reference" if refs else "first row")
                      for kind, f in sorted(r["fixed"].items()) if kind in base
                      for k in sorted(f) if f[k] != base[kind].get(k)]
        ref = _nearest_ref(r, refs) if r["role"] != "reference" else None
        if ref is None:
            continue
        r["reference"] = {"name": ref["name"], "clock_target_ps": ref["clock_target_ps"]}
        r["delta_pct"] = {}
        r["noise"] = []
        for k in _DELTA_FIELDS:
            a, b = r.get(k), ref.get(k)
            if a is None or not b:
                continue
            d = round(100.0 * (a - b) / b, 1)
            r["delta_pct"][k] = d
            if abs(d) < noise_pct:
                r["noise"].append(k)
    return {"noise_pct": noise_pct, "rows": rows}


def _fmt(v, nd=1):
    if v is None:
        return ""
    if isinstance(v, float):
        return ("%.3g" % v) if abs(v) < 0.01 and v else ("%.*f" % (nd, v))
    return str(v)


def to_markdown(doc):
    rows = doc["rows"]
    has_pwr = any("power_total_w" in r for r in rows)
    has_cpb = any("cycles_per_block" in r for r in rows)
    hdr = ["row", "clock ps", "achieved ps", "MHz", "area um2", "cells", "FF"]
    if has_cpb:
        hdr += ["cyc/blk", "Mblk/s", "um2*ns/blk"]
    if has_pwr:
        hdr += ["power mW", "leak uW"]
    hdr += ["vs reference"]
    lines = ["| " + " | ".join(hdr) + " |", "|" + "---|" * len(hdr)]
    for r in rows:
        name = r["name"] + (" (ref)" if r["role"] == "reference" else "")
        if r.get("flags"):
            name += " !"
        c = [name, _fmt(r.get("clock_target_ps")), _fmt(r.get("achieved_period_ps")),
             _fmt(r.get("fmax_mhz")), _fmt(r.get("area_um2")), _fmt(r.get("cells")),
             _fmt(r.get("ffs"))]
        if has_cpb:
            c += [_fmt(r.get("cycles_per_block")), _fmt(r.get("throughput_mblk_s"), 2),
                  _fmt(r.get("area_time"), 0)]
        if has_pwr:
            pt, pl = r.get("power_total_w"), r.get("power_leakage_w")
            c += [_fmt(pt * 1e3 if pt is not None else None, 3),
                  _fmt(pl * 1e6 if pl is not None else None, 4)]
        ds = ["%s %+.1f%%%s" % (k.replace("_um2", "").replace("_ps", "")
                                .replace("_w", ""), v,
                                "~" if k in r.get("noise", []) else "")
              for k, v in r.get("delta_pct", {}).items()]
        c.append(", ".join(ds))
        lines.append("| " + " | ".join(c) + " |")
    notes = ["", "Deltas marked ~ are under the %g%% noise threshold." % doc["noise_pct"]]
    for r in rows:
        for fl in r.get("flags", []):
            notes.append("- ! %s @ %s ps: %s" % (r["name"], r["clock_target_ps"], fl))
    return "\n".join(lines + notes) + "\n"


def to_csv(doc):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=_CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for r in doc["rows"]:
        w.writerow(r)
    return buf.getvalue()


async def Compare(ctxt, input) -> TaskDataResult:
    p = input.params
    items, markers = [], []
    for fs in input.inputs:
        kind = {"orfsQoR": "qor", "orfsPower": "power"}.get(getattr(fs, "filetype", ""))
        if kind is None:
            continue
        for fn in fs.files:
            path = os.path.join(fs.basedir, fn)
            with open(path) as f:
                items.append((fs.src, kind, json.load(f)))
    if not items:
        return TaskDataResult(status=1, output=[], markers=[TaskMarker(
            severity=SeverityE.Error, msg="Compare: no orfsQoR/orfsPower inputs")])
    doc = compare(merge_rows(items, list(p.rows or [])), float(p.noise_pct))
    for r in doc["rows"]:
        for fl in r["flags"]:
            markers.append(TaskMarker(severity=SeverityE.Warning,
                                      msg="Compare: %s @ %s ps: %s"
                                      % (r["name"], r["clock_target_ps"], fl)))
    with open(os.path.join(input.rundir, "compare.json"), "w") as f:
        json.dump(doc, f, indent=2)
    with open(os.path.join(input.rundir, "compare.md"), "w") as f:
        f.write(to_markdown(doc))
    with open(os.path.join(input.rundir, "compare.csv"), "w") as f:
        f.write(to_csv(doc))
    out = FileSet(src=input.name, filetype="orfsCompare", basedir=input.rundir,
                  files=["compare.json", "compare.md", "compare.csv"])
    return TaskDataResult(status=0, output=[out], changed=True, markers=markers)
