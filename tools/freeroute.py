"""Freerouting for a board whose planes are solid inner layers: export the Specctra DSN, take the plane nets out of it
(their pads reach the planes through vias placed beforehand, e.g. pcbgen.fanout_vias), route the rest around the
locked pre-routes and import the session.

    import freeroute
    pcbgen.set_plane_layers(pcb, ["In1.Cu", "In2.Cu", "In4.Cu"])   # power layers: Freerouting keeps off them
    ok = freeroute.run(pcb, drop_nets=("GND",), minutes=20)

What the DSN gets, beyond KiCad's export:
* every `(plane NET ...)` block of a dropped net goes, and the net leaves the network and its class; its wires and
  vias already on the board become keep-outs (the router must not run over them), its pads stay as obstacles;
* every clearance grows by `margin_um`, so the router's rounding never lands a track exactly on KiCad's limit;
* `keepouts`: extra (layer, [(x, y), ...] page mm) polygons only the router sees;
* `class_layers`: {net class: [layers]} keeps a class's routing on those layers (e.g. heavy supplies on the 1 oz
  outer layers);
* every net in its project net class (assign_classes: KiCad's scripted export leaves them all in kicad_default).

Split planes (supply islands on an inner layer, the rest of it GND): Freerouting connects a pin to a plane only when
the plane lies on a *signal* layer that the net may use (on a `power` layer, or with the layer taken from the net by
`use_layer` or a wire keep-out over the plane, it leaves the pin unrouted; Freerouting 2.1.0, tested 2026-12-02).
So leave the split layer out of set_plane_layers, give the islands to `split_planes` ({layer: [[(x, y)...] page
mm]}), and run() keeps wires off the rest of the layer with wire keep-outs (complement_rects); each pin then gets
its via down to its island. Fill the layer's GND zone after routing.

Locked tracks and vias are exported as protected wiring (KiCad marks them `(type protect)`), so the pair pre-routes
stay as they are. Caliper's layout.py has its own variant of this (plane-as-layer rules for its 4-layer boards).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess

import pcbnew

import pcbgen

JAR = os.environ.get("FREEROUTING_JAR", "/opt/freerouting/freerouting.jar")
_end = pcbgen.sexpr_end


def _blocks(s, head):
    """(start, end) of every s-expression in `s` that starts with `head`, outermost first."""
    out, i = [], 0
    while (i := s.find(head, i)) >= 0:
        j = _end(s, i)
        out.append((i, j))
        i = j
    return out


def dsn_token(net):
    """`net` as KiCad's DSN export writes it: bare, or in double quotes when it holds white space, parentheses or
    quotes (the sheet-path names of a hierarchical design, `CAP_EL_1 (experimental)`, ...)."""
    return net if re.fullmatch(r'[^\s()"]+', net) else f'"{net}"'


def _tokens_until_paren(s, i):
    """The tokens (bare or quoted) of `s` from `i` up to the first unquoted "(" or ")", and that position."""
    out = []
    while True:
        m = re.compile(r'\s*("[^"]*"|[^\s()"]+)?').match(s, i)
        i = m.end()
        if not m.group(1):
            return out, i
        out.append(m.group(1))


def drop_net(s, net):
    """The DSN text `s` without net `net` (its plain name; quoting is handled): planes, network entry and class
    membership removed, its wires and vias turned into keep-outs on their layers. Wire and via entries are taken as
    whole s-expressions, so one that KiCad wraps onto a second line (a long quoted name) goes as a whole."""
    tok = dsn_token(net)
    for i, j in reversed(_blocks(s, f"(plane {tok} ")):
        s = s[:i] + s[j:]
    m = re.search(r"\(net %s\s" % re.escape(tok), s)
    if m:
        s = s[:m.start()] + s[_end(s, m.start()):]
    out, pos = [], 0
    for m in re.finditer(r"\(class ", s):
        if m.start() < pos:
            continue
        end = _end(s, m.start())
        names, k = _tokens_until_paren(s, m.end())
        if tok in names[1:]:
            names = [names[0]] + [n for n in names[1:] if n != tok]
            block = (f"(class {' '.join(names)}\n      " + s[k:end].lstrip()) if len(names) > 1 else ""
        else:
            block = s[m.start():end]
        out += [s[pos:m.start()], block]
        pos = end
    out.append(s[pos:])
    s = "".join(out)
    layers = re.findall(r"\(layer (\S+)\s*\(type signal", s)
    keep, cut = [], []
    for kind in ("wire", "via"):
        for i, j in _blocks(s, f"({kind} "):
            blk = " ".join(s[i:j].split())
            if f"(net {tok})" not in blk:
                continue
            if kind == "wire":
                w = re.search(r"\(path (\S+) ([0-9.]+) ([^)]*)\)", blk)
                keep.append(f'    (keepout "" (path {w.group(1)} {w.group(2)} {w.group(3).strip()}))')
            else:
                v = re.match(r'\(via "([^"]+)"\s+([-0-9.]+) ([-0-9.]+)', blk)
                dia = re.search(r"Via\[[0-9]+-[0-9]+\]_([0-9.]+):", v.group(1))
                d = float(dia.group(1)) if dia else 500.0
                keep += [f'    (keepout "" (circle {lay} {d:g} {v.group(2)} {v.group(3)}))' for lay in layers]
            k = j
            while k < len(s) and s[k] in " \t":
                k += 1
            if s.startswith("\n", k):
                k += 1
            cut.append((i, k))
    for i, k in sorted(cut, reverse=True):
        s = s[:i] + s[k:]
    return _add_structure(s, keep)


def _add_structure(s, lines):
    if not lines:
        return s
    st = s.find("(structure")
    end = _end(s, st)
    return s[:end - 1] + "\n".join(lines) + "\n  )" + s[end:]


def clearance_margin(s, margin_um):
    return re.sub(r"\(clearance ([0-9.]+)", lambda m: f"(clearance {float(m.group(1)) + margin_um:g}", s)


def keepout_lines(polys, kind="keepout"):
    """DSN keep-outs from (layer, [(x, y), ...] page mm). KiCad's DSN frame is page um with y negated. `kind`:
    keepout (wires and vias), wire_keepout or via_keepout."""
    out = []
    for layer, pts in polys:
        xy = " ".join(f"{1000 * x:.1f} {-1000 * y:.1f}" for x, y in list(pts) + list(pts[:1]))
        out.append(f'    ({kind} "" (polygon {layer} 0 {xy}))')
    return out


def complement_rects(area, islands):
    """Rectangles (x0, y0, x1, y1) covering the box `area` (x0, y0, x1, y1) less the rectilinear `islands` (lists of
    (x, y) vertices, axis-parallel edges): the grid of every island vertex's x and y, its cells outside all islands,
    merged along x. A slanted island edge is refused (the grid would misplace it)."""
    xs, ys = {area[0], area[2]}, {area[1], area[3]}
    for poly in islands:
        for (x0, y0), (x1, y1) in zip(poly, list(poly[1:]) + [poly[0]]):
            if x0 != x1 and y0 != y1:
                raise ValueError(f"complement_rects: island edge ({x0}, {y0})-({x1}, {y1}) is not axis-parallel")
        for x, y in poly:
            xs.add(min(max(x, area[0]), area[2]))
            ys.add(min(max(y, area[1]), area[3]))
    xs, ys = sorted(xs), sorted(ys)

    def inside(px, py, poly):
        c = False
        for (x0, y0), (x1, y1) in zip(poly, list(poly[1:]) + [poly[0]]):
            if (y0 > py) != (y1 > py) and px < x0 + (py - y0) * (x1 - x0) / (y1 - y0):
                c = not c
        return c
    out = []
    for j in range(len(ys) - 1):
        run = None
        for i in range(len(xs) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            free = not any(inside(cx, cy, p) for p in islands)
            if free and run is None:
                run = xs[i]
            if not free and run is not None:
                out.append((run, ys[j], xs[i], ys[j + 1]))
                run = None
        if run is not None:
            out.append((run, ys[j], xs[-1], ys[j + 1]))
    return out


def _board_box(pcb):
    b = pcbnew.LoadBoard(pcb)
    bb = b.GetBoardEdgesBoundingBox()
    return (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))


def project_netclasses(pro):
    """({class: settings}, [(pattern, class)]) from a KiCad project's net_settings (settings in mm, as the .kicad_pro
    holds them; patterns in file order)."""
    if not os.path.exists(pro):
        return {}, []
    with open(pro, encoding="utf-8") as f:
        ns = json.load(f).get("net_settings", {})
    classes = {c["name"]: c for c in ns.get("classes", [])}
    pats = [(a["pattern"], a["netclass"]) for a in ns.get("netclass_patterns") or []]
    return classes, pats


def netclass_of(net, pats):
    """The class KiCad's patterns give `net` (wildcards * and ? on the full name, first match wins), or None."""
    return next((k for pat, k in pats if fnmatch.fnmatchcase(net, pat)), None)


def _tokens(text):
    return re.findall(r'"[^"]*"|[^\s()]+', text)


def _bare(tok):
    return tok[1:-1] if tok.startswith('"') else tok


def assign_classes(s, pro):
    """Put each net of the DSN in its KiCad net class, from the project's own patterns. KiCad 10's Specctra export
    run from a script puts every net in `kicad_default` (a board loaded by pcbnew.LoadBoard has the project's class
    definitions but not its pattern assignments: even NET_SETTINGS.GetEffectiveNetClass answers Default), so the
    router would run power nets at the default width and a `use_layers` rule would have no class to act on.
    Default's block is left as KiCad wrote it (its rule is right); every other class with nets gets a block with
    its track width and clearance and Default's via. Patterns are KiCad wildcards (* and ?) on the full net name;
    the first that matches wins. Returns (dsn text, {class: net count})."""
    classes, pats = project_netclasses(pro)
    blocks = _blocks(s, "(class ")
    if not pats or not blocks:
        return s, {}
    default_start, default_end = blocks[0]
    block = s[default_start:default_end]
    c = block.index("(circuit")
    head = _tokens(block[len("(class "):c])
    name, toks = head[0], head[1:]
    circuit = block[c:block.index("(rule")].rstrip()
    by_cls = {}
    keep = []
    for tok in toks:
        net = _bare(tok)
        cls = netclass_of(net, pats)
        if cls and cls != "Default" and cls in classes:
            by_cls.setdefault(cls, []).append(tok)
        else:
            keep.append(tok)
    new = [f"(class {name} " + " ".join(keep) + "\n      " + block[c:]]
    for cls, nets in by_cls.items():
        k = classes[cls]
        cname = f'"{cls}"' if re.search(r"[\s()\"]", cls) else cls
        new.append(f"(class {cname} " + " ".join(nets) + "\n      " + circuit + "\n      (rule\n        "
                   f"(width {k['track_width'] * 1000:g})\n        (clearance {k['clearance'] * 1000:g})\n      )\n    )")
    s = s[:default_start] + "\n    ".join(new) + s[default_end:]
    return s, {k: len(v) for k, v in by_cls.items()}


def use_layers(s, class_layers):
    """Restrict the routing of each class in `class_layers` to its layers (a `use_layer` rule in its circuit). A
    class the DSN does not hold is an error: the rule would silently not apply."""
    for cls, layers in class_layers.items():
        m = re.search(r"\(class %s\s" % re.escape(cls), s)
        if not m:
            raise ValueError(f"class_layers: the DSN has no class {cls!r} (no net of the board is in it)")
        end = _end(s, m.start())
        block = s[m.start():end]
        c = block.index("(circuit") + len("(circuit")
        block = block[:c] + "\n        (use_layer " + " ".join(layers) + ")" + block[c:]
        s = s[:m.start()] + block + s[end:]
    return s


def prepare(pcb, dsn, drop_nets=("GND",), margin_um=10, keepouts=(), class_layers=None, split_planes=None):
    """The DSN Freerouting gets: KiCad's export, with the nets in their project net classes (assign_classes), the
    plane nets dropped, the clearances widened by `margin_um`, extra keep-outs and per-class layer rules. Returns
    {class: net count} of the classes assigned."""
    pcbgen.export_dsn(pcb, dsn)
    with open(dsn, encoding="utf-8") as f:
        s = f.read()
    assert "(resolution um" in s, "unexpected DSN units"
    s, counts = assign_classes(s, os.path.splitext(pcb)[0] + ".kicad_pro")
    for n in drop_nets:
        s = drop_net(s, n)
    s = clearance_margin(s, margin_um)
    s = _add_structure(s, keepout_lines(keepouts))
    if split_planes:
        box = _board_box(pcb)
        for layer, islands in split_planes.items():
            if re.search(r"\(layer %s\s*\(type power" % re.escape(layer), s):
                raise ValueError(f"split_planes: {layer} is a power layer in the DSN (leave it out of "
                                 "set_plane_layers): Freerouting would not connect pins to its islands")
            rects = complement_rects(box, islands)
            s = _add_structure(s, keepout_lines([(layer, [(a, b_), (c, b_), (c, d), (a, d)])
                                                 for a, b_, c, d in rects], kind="wire_keepout"))
    s = use_layers(s, class_layers or {})
    with open(dsn, "w", encoding="utf-8") as f:
        f.write(s)
    return counts


def run(pcb, drop_nets=("GND",), minutes=20, threads=1, optimizer_passes=20, margin_um=10, keepouts=(),
        class_layers=None, split_planes=None, log=print, jar=JAR):
    """Route `pcb` in place. Returns True when a session came back and was imported. `split_planes`: see the module
    docstring."""
    if not os.path.exists(jar):
        raise SystemExit(f"Freerouting jar not found ({jar}); set FREEROUTING_JAR")
    dsn = pcb.replace(".kicad_pcb", ".dsn")
    ses = pcb.replace(".kicad_pcb", ".ses")
    rlog = pcb.replace(".kicad_pcb", ".freerouting.log")
    if os.path.exists(ses):
        os.remove(ses)
    counts = prepare(pcb, dsn, drop_nets, margin_um, keepouts, class_layers, split_planes)
    if counts:
        log("Freerouting classes: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    with open(rlog, "w") as f:
        # Freerouting 2.1 can hang after its job timeout: give it the budget plus 10 minutes, then kill it
        try:
            subprocess.run(["java", "-jar", jar, "-de", dsn, "-do", ses, "-mt", str(threads),
                            f"--router.job_timeout={minutes // 60:02d}:{minutes % 60:02d}:00",
                            f"--router.optimizer.max_passes={optimizer_passes}", "--gui.enabled=false"],
                           timeout=(minutes + 10) * 60, stdout=f, stderr=subprocess.STDOUT)
        except subprocess.TimeoutExpired:
            log("WARN: Freerouting did not finish in time and was killed")
    if not os.path.exists(ses):
        log(f"WARN: Freerouting produced no session file (see {rlog})")
        return False
    pcbgen.import_ses(pcb, ses, pcb)
    for f in (dsn, ses):
        os.remove(f)
    return True
