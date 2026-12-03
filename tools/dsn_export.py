"""Router hand-off: a board's pre-route state as a Specctra DSN, plus a constraints sidecar for oxide-route.

    $PY tools/dsn_export.py BOARD.kicad_pcb OUTDIR [--pre-route] [--keep-zone NAME ...] [--drop NET ...]
                            [--plane LAYER=NET ...] [--margin-um N]

writes OUTDIR/<name>.dsn, OUTDIR/<name>.constraints.toml and, with --pre-route, OUTDIR/<name>-preroute.kicad_pcb
(+ .kicad_pro) that the DSN was made from, for importing a session back (pcbgen.import_ses).

* The DSN is freeroute.prepare's: every net in its project net class, the dropped nets' copper turned into keep-outs,
  per-class layer rules and split-plane keep-outs when given (boards pass what their own Freerouting step passes).
* `pre_route` strips a routed board back to what the router started from: every unlocked track and via goes, the
  zones are unfilled, and zones not named in `keep_zones` (the post-route pours) are removed; rule areas stay.
* The sidecar (oxide-route's constraints.toml) carries what a DSN cannot: the stack-up (copper layers in order,
  `planes` as plane layers with their net), each project class's width / clearance / pair gap with per-layer
  overrides (`layer_rules`), and every differential pair found by name (`_P/_N`, `_DP/_DN`, `_DP/_DM`, `+/-`) whose
  class has a pair gap, listed explicitly so a router need not infer it.
* Plane nets are kept in the DSN by default (oxide-route treats a plane net itself); pass `drop_nets` for the
  Freerouting convention."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbnew  # noqa: E402

import freeroute  # noqa: E402

PAIR_SUFFIXES = (("_P", "_N"), ("_DP", "_DN"), ("_DP", "_DM"), ("+", "-"))
NM = 1_000_000          # nm per mm


def strip_to_preroute(src, dst, keep_zones=None):
    """Copy board `src` (and its .kicad_pro) to `dst` without its unlocked tracks and vias, zones unfilled, and the
    zones not in `keep_zones` removed (None keeps every zone). Rule areas always stay. Returns (tracks, vias, zones)
    removed."""
    shutil.copy(os.path.splitext(src)[0] + ".kicad_pro", os.path.splitext(dst)[0] + ".kicad_pro")
    b = pcbnew.LoadBoard(src)
    gone = [t for t in b.GetTracks() if not t.IsLocked()]
    vias = sum(1 for t in gone if t.Type() == pcbnew.PCB_VIA_T)
    for t in gone:
        b.Delete(t)
    zones = 0
    for z in list(b.Zones()):
        if z.GetIsRuleArea():
            continue
        if keep_zones is None or z.GetZoneName() in keep_zones:
            z.UnFill()
        else:
            b.Delete(z)
            zones += 1
    pcbnew.SaveBoard(dst, b)
    return len(gone) - vias, vias, zones


def find_pairs(nets):
    """(p, n) net pairs found by name suffix, each net at most once, sorted."""
    nets, used, out = set(nets), set(), []
    for name in sorted(nets):
        for ps, ns in PAIR_SUFFIXES:
            if name.endswith(ps) and (other := name[:-len(ps)] + ns) in nets:
                if name not in used and other not in used:
                    out.append((name, other))
                    used |= {name, other}
                break
    return out


def _q(s):
    return json.dumps(s)


def constraints_toml(pcb, planes=None, layer_rules=None, min_trace=None, min_clearance=None):
    """oxide-route constraints.toml text for board `pcb` (its .kicad_pro next to it). `planes`: {layer: net};
    `layer_rules`: {class: {layer: (width mm, pair gap mm or None)}}."""
    planes, layer_rules = planes or {}, layer_rules or {}
    b = pcbnew.LoadBoard(pcb)
    classes, pats = freeroute.project_netclasses(os.path.splitext(pcb)[0] + ".kicad_pro")
    nets = sorted({p.GetNetname() for fp in b.GetFootprints() for p in fp.Pads() if p.GetNetname()})
    # the project's patterns first (a board loaded by pcbnew.LoadBoard does not apply them), else the class the net
    # carries in the board itself
    cls_of = {n: freeroute.netclass_of(n, pats) or b.FindNet(n).GetNetClassName() for n in nets}
    cls_of = {n: ("kicad_default" if c in (None, "", "Default") else c) for n, c in cls_of.items()}
    ds = b.GetDesignSettings()

    def board_min(given, rule, field):
        # the board's own minimum, else (a board may leave it at 0) the smallest class value
        if given:
            return round(given * NM)
        return rule if rule > 0 else round(min(k[field] for k in classes.values() if k.get(field)) * NM)
    lines = ["# oxide-route sidecar written by tools/dsn_export.py: stack-up, layer-aware classes, pairs", "",
             "[board]",
             f"min_trace_width_nm = {board_min(min_trace, ds.m_TrackMinWidth, 'track_width')}",
             f"min_clearance_nm = {board_min(min_clearance, ds.m_MinClearance, 'clearance')}",
             f"min_via_drill_nm = {board_min(None, ds.m_MinThroughDrill, 'via_drill')}", ""]
    for lid in b.GetEnabledLayers().CuStack():
        name = b.GetLayerName(lid)
        lines += ["[[stackup.layers]]", f"name = {_q(name)}"]
        lines += [f'type = "plane"', f"net = {_q(planes[name])}"] if name in planes else ['type = "signal"']
        lines.append("")
    # pairs: both nets in one class other than the default; only those classes get a pair gap (KiCad gives every
    # class one, 0.25 mm by default, which would invite a router to couple any two nets with matching names)
    pairs = [(p, n, cls_of[p]) for p, n in find_pairs(nets) if cls_of[p] == cls_of[n] != "kicad_default"]
    pair_classes = {c for _p, _n, c in pairs}
    for cname, k in sorted(classes.items()):
        cname = "kicad_default" if cname == "Default" else cname
        lines.append(f"[net_classes.{_q(cname)}]")
        lines.append(f"trace_width_nm = {round(k['track_width'] * NM)}")
        lines.append(f"clearance_nm = {round(k['clearance'] * NM)}")
        if cname in pair_classes and k.get("diff_pair_gap"):
            lines.append(f"diff_pair_gap_nm = {round(k['diff_pair_gap'] * NM)}")
        for layer, (w, gap) in sorted(layer_rules.get(cname, {}).items()):
            lines += [f"  [net_classes.{_q(cname)}.layers.{_q(layer)}]", f"  trace_width_nm = {round(w * NM)}",
                      f"  clearance_nm = {round(k['clearance'] * NM)}"]
            if gap:
                lines.append(f"  diff_pair_gap_nm = {round(gap * NM)}")
        lines.append("")
    for p, n, c in pairs:
        lines += ["[[diff_pairs]]", f"name = {_q(p.rsplit('/', 1)[-1])}", f"p_net = {_q(p)}", f"n_net = {_q(n)}",
                  f"net_class = {_q(c)}", ""]
    return "\n".join(lines)


def export(pcb, outdir, pre_route=False, keep_zones=None, drop_nets=(), planes=None, layer_rules=None,
           margin_um=0, keepouts=(), class_layers=None, split_planes=None, log=print):
    """Write <outdir>/<name>.dsn and <name>.constraints.toml (see the module docstring). Returns the DSN path."""
    os.makedirs(outdir, exist_ok=True)
    name = os.path.splitext(os.path.basename(pcb))[0]
    src = pcb
    if pre_route:
        src = os.path.join(outdir, name + "-preroute.kicad_pcb")
        t, v, z = strip_to_preroute(pcb, src, keep_zones)
        log(f"{name}: pre-route state without {t} unlocked tracks, {v} vias, {z} pours")
    dsn = os.path.join(outdir, name + ".dsn")
    counts = freeroute.prepare(src, dsn, drop_nets=drop_nets, margin_um=margin_um, keepouts=keepouts,
                               class_layers=class_layers, split_planes=split_planes)
    with open(os.path.join(outdir, name + ".constraints.toml"), "w", encoding="utf-8", newline="\n") as f:
        f.write(constraints_toml(src, planes, layer_rules))
    log(f"{name}: {dsn} ({os.path.getsize(dsn)} bytes; classes {counts or 'as exported'})")
    return dsn


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pcb")
    ap.add_argument("outdir")
    ap.add_argument("--pre-route", action="store_true", help="strip unlocked copper and pours first")
    ap.add_argument("--keep-zone", action="append", default=None, help="zone to keep with --pre-route (repeat)")
    ap.add_argument("--drop", action="append", default=[], help="net to drop (repeat; Freerouting convention)")
    ap.add_argument("--plane", action="append", default=[], help="LAYER=NET plane layer for the sidecar (repeat)")
    ap.add_argument("--margin-um", type=float, default=0)
    a = ap.parse_args(argv)
    export(a.pcb, a.outdir, a.pre_route, a.keep_zone, tuple(a.drop),
           dict(p.split("=", 1) for p in a.plane), margin_um=a.margin_um)


if __name__ == "__main__":
    main()
