"""Fabrication outputs: gerbers, drill, JLCPCB BOM, PDFs, renders (the CPL is written and checked by jlcplace: jlcplace_gate.py)."""

from __future__ import annotations

import csv
import os
import subprocess
import zipfile
from collections import OrderedDict

import pcbgen


def run(*args):
    r = subprocess.run(list(args), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(args)}\n{r.stdout}\n{r.stderr}")
    return r.stdout


def gerbers(pcb, outdir, layers=4):
    gdir = os.path.join(outdir, "gerbers")
    os.makedirs(gdir, exist_ok=True)
    cu = pcbgen.cu_layer_names(layers)
    lay = cu + ["F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen", "F.Mask", "B.Mask", "Edge.Cuts"]
    run("kicad-cli", "pcb", "export", "gerbers", "--layers", ",".join(lay), "--subtract-soldermask",
        "--use-drill-file-origin", "-o", gdir + "/", pcb)
    run("kicad-cli", "pcb", "export", "drill", "--format", "excellon", "--drill-origin", "plot",
        "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", "-o", gdir + "/", pcb)
    zpath = os.path.join(outdir, "gerbers.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)):
            z.write(os.path.join(gdir, f), f)
    return zpath


def pos_csv(pcb, out_csv):
    """KiCad's own placement file (both sides, mm, from the drill/plot origin like the gerbers, DNP left out). Its
    rotations follow the footprints' library zero, not JLC's: for assemblers other than JLC."""
    run("kicad-cli", "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
        "--use-drill-file-origin", "--exclude-dnp", "-o", out_csv, pcb)
    return out_csv


VARIANT_FIELD = "Variants"


def fitted(fields, variant):
    """Assembly variants: a part whose `Variants` field lists variant names (comma separated, e.g. "2H" for the
    second video head) is fitted only in those; a part without the field is fitted in every variant. `variant`
    None means the full board (everything fitted)."""
    names = [v.strip() for v in fields.get(VARIANT_FIELD, "").split(",") if v.strip()]
    return variant is None or not names or variant in names


def variant_board(pcb, out_pcb, variant):
    """A copy of board `pcb` (and its project) with every part not fitted in `variant` marked DNP, for the BOM,
    CPL and placement check of that variant (the copper is the same board). Returns the refs made DNP."""
    import shutil
    import pcbnew
    b = pcbnew.LoadBoard(pcb)
    dnp = []
    for fp in b.GetFootprints():
        fields = {f.GetName(): f.GetText() for f in fp.GetFields()}
        if not fitted(fields, variant):
            fp.SetDNP(True)
            dnp.append(fp.GetReference())
    pro = pcb.replace(".kicad_pcb", ".kicad_pro")
    if os.path.exists(pro):
        shutil.copyfile(pro, out_pcb.replace(".kicad_pcb", ".kicad_pro"))
    pcbnew.SaveBoard(out_pcb, b)
    return sorted(dnp, key=_refkey)


def jlc_bom(netlist_path, out_csv, variant=None):
    comps, _ = pcbgen.load_netlist(netlist_path)
    groups: "OrderedDict[tuple, list]" = OrderedDict()
    for ref, c in sorted(comps.items(), key=lambda kv: _refkey(kv[0])):
        if not c["footprint"] or c["fields"].get("DNP") or "dnp" in c["props"]:
            continue
        if not fitted(c["fields"], variant):
            continue
        if "exclude_from_bom" in c["props"]:
            continue
        key = (c["value"], c["footprint"].split(":")[-1], c["fields"].get("LCSC", ""), c["fields"].get("MPN", ""))
        groups.setdefault(key, []).append(ref)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "MPN", "Qty"])
        for (val, fp, lcsc, mpn), refs in groups.items():
            w.writerow([val, ",".join(refs), fp, lcsc, mpn, len(refs)])
    return out_csv


def _refkey(ref):
    import re
    m = re.match(r"([A-Za-z#]+)(\d+)", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)
