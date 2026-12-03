"""Build a KiCad 10 board from a KiCad netlist using the pcbnew Python API.

Footprints are linked to their schematic symbols (KIID paths), so
"Update PCB from Schematic" in KiCad keeps working on the generated board.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess

import pcbnew

import sexpr
from sexpr import find, find_all

MM = pcbnew.FromMM
_FP_CACHE = {}
FP_DIR = os.environ.get("KICAD10_FOOTPRINT_DIR", "/usr/share/kicad/footprints")


def vec(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def cu_layer_names(n):
    """Copper layer names of an n-layer board in stack order: F.Cu, In1.Cu .. In(n-2).Cu, B.Cu."""
    if n < 2:
        raise ValueError(f"a board has at least 2 copper layers, not {n}")
    return ["F.Cu"] + [f"In{i}.Cu" for i in range(1, n - 1)] + ["B.Cu"]


def copper_layers(b):
    """The board's copper layer IDs in stack order (top to bottom)."""
    return [b.GetLayerID(name) for name in cu_layer_names(b.GetCopperLayerCount())]


def load_netlist(path):
    n = sexpr.parse(open(path, encoding="utf-8").read())
    comps = {}
    for c in find_all(find(n, "components"), "comp"):
        ref = str(find(c, "ref")[1])
        fields = {}
        fl = find(c, "fields")
        if fl:
            for f in find_all(fl, "field"):
                name = str(find(f, "name")[1])
                fields[name] = str(f[2]) if len(f) > 2 else ""
        props = {}
        for p in find_all(c, "property"):
            v = find(p, "value")
            props[str(find(p, "name")[1])] = str(v[1]) if v else ""
        for k in ("MPN", "LCSC", "Manufacturer", "DNP"):
            if props.get(k) and not fields.get(k):
                fields[k] = props[k]
        sp = find(c, "sheetpath")
        comps[ref] = dict(
            ref=ref,
            value=str(find(c, "value")[1]),
            footprint=str(find(c, "footprint")[1]) if find(c, "footprint") else "",
            fields=fields,
            props=props,
            sheet_tstamps=str(find(sp, "tstamps")[1]),
            sheet_names=str(find(sp, "names")[1]),
            tstamp=str(find(c, "tstamps")[1]),
        )
    nets = {}
    for net in find_all(find(n, "nets"), "net"):
        name = str(find(net, "name")[1])
        nets[name] = [(str(find(nd, "ref")[1]), str(find(nd, "pin")[1])) for nd in find_all(net, "node")]
    return comps, nets


def export_netlist(sch_path, out_path):
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", out_path, sch_path],
                   check=True, capture_output=True)
    return out_path


def set_field_hidden(fp, name, text):
    """Copy a symbol field into the footprint's field of that name, hidden, as KiCad's "Update PCB from Schematic"
    does (KiCad 10's schematic parity reports a difference as footprint_symbol_field_mismatch). Returns True if it
    changed. (KiCad 10: GetField(name) returns None for a missing field; 9 had Has/GetFieldByName.)"""
    if not text:
        return False
    fld = fp.GetField(name)
    if fld is not None and fld.GetText() == text:
        return False
    if fld is not None:
        fld.SetText(text)
    else:
        fp.SetField(name, text)
        fld = fp.GetField(name)
    if fld:
        fld.SetVisible(False)
    return True


def set_description(fp, text):
    return set_field_hidden(fp, "Description", text)


class BoardBuilder:
    def __init__(self, copper_layers=4, extra_fp_libs: dict | None = None, board=None):
        if board is None:
            board = pcbnew.BOARD()
            board.SetCopperLayerCount(copper_layers)
        self.board = board
        self.fp_libs = dict(extra_fp_libs or {})
        self.footprints: dict[str, pcbnew.FOOTPRINT] = {fp.GetReference(): fp for fp in board.GetFootprints()}
        self.nets: dict[str, pcbnew.NETINFO_ITEM] = {}
        for name, ni in board.GetNetsByName().items():
            self.nets[str(name)] = ni

    @classmethod
    def load(cls, path, extra_fp_libs=None):
        return cls(extra_fp_libs=extra_fp_libs, board=pcbnew.LoadBoard(path))

    # -- design rules ---------------------------------------------------------
    def rules(self, track=0.15, clearance=0.15, via=0.45, via_drill=0.25, edge=0.3, hole_clear=0.2):
        ds = self.board.GetDesignSettings()
        ds.m_MinResolvedSpokes = 1
        ds.m_TrackMinWidth = MM(0.1)
        ds.m_MinClearance = MM(0.1)
        ds.m_ViasMinSize = MM(0.4)
        ds.m_MinThroughDrill = MM(0.2)
        ds.m_CopperEdgeClearance = MM(edge)
        ds.m_HoleClearance = MM(hole_clear)
        ns = ds.m_NetSettings
        nc = ns.GetDefaultNetclass()
        nc.SetTrackWidth(MM(track))
        nc.SetClearance(MM(clearance))
        nc.SetViaDiameter(MM(via))
        nc.SetViaDrill(MM(via_drill))
        return ds

    def netclass(self, name, nets, track, clearance=0.15, via=0.6, via_drill=0.3, dp_width=None, dp_gap=None,
                 dp_via_gap=None):
        """A net class with its pattern assignments. A differential-pair class also gives `dp_width` / `dp_gap`
        (and `dp_via_gap`): KiCad treats nets named `<base>_P` / `<base>_N` (or `+` / `-`) as a pair and checks the
        pair rules on them. KiCad 10 keeps classes in the project file: see write_project_netclasses()."""
        ns = self.board.GetDesignSettings().m_NetSettings
        nc = pcbnew.NETCLASS(name)
        nc.SetTrackWidth(MM(track))
        nc.SetClearance(MM(clearance))
        nc.SetViaDiameter(MM(via))
        nc.SetViaDrill(MM(via_drill))
        if dp_width is not None:
            nc.SetDiffPairWidth(MM(dp_width))
        if dp_gap is not None:
            nc.SetDiffPairGap(MM(dp_gap))
        if dp_via_gap is not None:
            nc.SetDiffPairViaGap(MM(dp_via_gap))
        ns.SetNetclass(name, nc)
        for n in nets:
            ns.SetNetclassPatternAssignment(n, name)

    # -- geometry ---------------------------------------------------------------
    def circle(self, layer, cx, cy, r, width=0.1):
        s = pcbnew.PCB_SHAPE(self.board)
        s.SetShape(pcbnew.SHAPE_T_CIRCLE)
        s.SetCenter(vec(cx, cy))
        s.SetEnd(vec(cx + r, cy))
        s.SetLayer(layer)
        s.SetWidth(MM(width))
        self.board.Add(s)
        return s

    def polyline(self, layer, pts, width=0.1, closed=True):
        seq = list(pts) + ([pts[0]] if closed else [])
        for (x0, y0), (x1, y1) in zip(seq, seq[1:]):
            s = pcbnew.PCB_SHAPE(self.board)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(vec(x0, y0))
            s.SetEnd(vec(x1, y1))
            s.SetLayer(layer)
            s.SetWidth(MM(width))
            self.board.Add(s)

    def arc(self, layer, cx, cy, r, a0, a1, width=0.1):
        """Arc from angle a0 to a1 (degrees, CCW on screen with y down = clockwise math)."""
        s = pcbnew.PCB_SHAPE(self.board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        am = (a0 + a1) / 2
        p = lambda a: vec(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        s.SetArcGeometry(p(a0), p(am), p(a1))
        s.SetLayer(layer)
        s.SetWidth(MM(width))
        self.board.Add(s)
        return s

    def text(self, layer, s, x, y, size=1.0, thickness=0.15, angle=0, mirror=False):
        t = pcbnew.PCB_TEXT(self.board)
        t.SetText(s)
        t.SetPosition(vec(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
        t.SetTextThickness(MM(thickness))
        t.SetTextAngleDegrees(angle)
        t.SetMirrored(mirror)
        self.board.Add(t)
        return t

    @staticmethod
    def circle_pts(cx, cy, r, n=72, a0=0.0, a1=360.0):
        return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n)]

    def zone(self, net, layers, pts, priority=0, clearance=0.2, min_width=0.2, thermal_gap=0.3,
             spoke=0.3, name=""):
        z = pcbnew.ZONE(self.board)
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(l)
        z.SetLayerSet(ls)
        if net:
            z.SetNet(self.net(net))
        z.SetAssignedPriority(priority)
        z.SetLocalClearance(MM(clearance))
        z.SetMinThickness(MM(min_width))
        z.SetThermalReliefGap(MM(thermal_gap))
        z.SetThermalReliefSpokeWidth(MM(spoke))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        if name:
            z.SetZoneName(name)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in pts:
            ol.Append(MM(x), MM(y))
        self.board.Add(z)
        return z

    def keepout(self, layers, pts, tracks=True, vias=True, pads=True, pours=True, footprints=False, name=""):
        z = pcbnew.ZONE(self.board)
        z.SetIsRuleArea(True)
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(l)
        z.SetLayerSet(ls)
        z.SetDoNotAllowTracks(tracks)
        z.SetDoNotAllowVias(vias)
        z.SetDoNotAllowPads(pads)
        z.SetDoNotAllowZoneFills(pours)
        z.SetDoNotAllowFootprints(footprints)
        if name:
            z.SetZoneName(name)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in pts:
            ol.Append(MM(x), MM(y))
        self.board.Add(z)
        return z

    def edge_band_keepout(self, outline_pts, inset=0.45, outset=1.0, name="EDGE_KEEPOUT"):
        """Rule area (no tracks/vias) in a band along the board edge, so autorouters keep clear."""
        base = pcbnew.SHAPE_POLY_SET()
        base.NewOutline()
        for x, y in outline_pts:
            base.Append(MM(x), MM(y))
        outer = pcbnew.SHAPE_POLY_SET(base)
        outer.Inflate(MM(outset), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.01))
        inner = pcbnew.SHAPE_POLY_SET(base)
        inner.Inflate(-MM(inset), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.01))
        outer.BooleanSubtract(inner)
        z = pcbnew.ZONE(self.board)
        z.SetIsRuleArea(True)
        z.SetLayerSet(pcbnew.LSET.AllCuMask())
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowZoneFills(False)
        z.SetDoNotAllowFootprints(False)
        z.SetZoneName(name)
        ol = z.Outline()  # copy into the zone's own polygon set (SetOutline would take ownership)
        for i in range(outer.OutlineCount()):
            ol.NewOutline()
            chain = outer.Outline(i)
            for k in range(chain.PointCount()):
                pt = chain.CPoint(k)
                ol.Append(pt.x, pt.y)
            for h in range(outer.HoleCount(i)):
                ol.NewHole()
                hc = outer.Hole(i, h)
                for k in range(hc.PointCount()):
                    pt = hc.CPoint(k)
                    ol.Append(pt.x, pt.y, -1, h)
        self.board.Add(z)
        return z

    # -- nets & footprints ------------------------------------------------------
    def net(self, name):
        if name not in self.nets:
            ni = pcbnew.NETINFO_ITEM(self.board, name)
            self.board.Add(ni)
            self.nets[name] = ni
        return self.nets[name]

    def _lib_path(self, nick):
        if nick in self.fp_libs:
            return self.fp_libs[nick]
        return os.path.join(FP_DIR, nick + ".pretty")

    def load_footprint(self, fpid):
        """A fresh copy of a library footprint. The library copy is loaded once: FootprintLoad parses the whole
        .pretty directory and leaks memory on every call."""
        nick, name = fpid.split(":", 1)
        key = (self._lib_path(nick), name)
        if key not in _FP_CACHE:
            _FP_CACHE[key] = pcbnew.FootprintLoad(*key)
        if _FP_CACHE[key] is None:
            raise KeyError(f"footprint {fpid} not found")
        fp = pcbnew.FOOTPRINT(_FP_CACHE[key])
        fp.SetFPIDAsString(fpid)
        return fp

    def place_from_netlist(self, comps, nets, placement, default=(0.0, 0.0, 0.0, "F")):
        pin_net = {}
        for name, nodes in nets.items():
            for ref, pin in nodes:
                pin_net[(ref, pin)] = name
        for ref, c in sorted(comps.items()):
            if not c["footprint"]:
                continue
            fp = self.load_footprint(c["footprint"])
            fp.SetReference(ref)
            fp.SetValue(c["value"])
            fp.SetPath(pcbnew.KIID_PATH(c["sheet_tstamps"] + c["tstamp"]))
            fp.SetSheetname(c["sheet_names"].strip("/").split("/")[-1] if c["sheet_names"] != "/" else "")
            # every symbol field, hidden, as "Update PCB from Schematic" does: KiCad 10's parity compares custom
            # fields too (footprint_symbol_field_mismatch, e.g. a missing JLC field)
            for k, v in c["fields"].items():
                if k not in ("Reference", "Value", "Footprint"):
                    set_field_hidden(fp, k, v)
            if c["props"].get("dnp") is not None or c["fields"].get("DNP"):
                fp.SetDNP(True)
            if "exclude_from_bom" in c["props"]:
                fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
            self.board.Add(fp)
            x, y, rot, side = placement.get(ref, default)
            if side == "B":
                fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
            fp.SetPosition(vec(x, y))
            fp.SetOrientationDegrees(rot)
            for pad in fp.Pads():
                net = pin_net.get((ref, pad.GetNumber()))
                if net:
                    pad.SetNet(self.net(net))
            self.footprints[ref] = fp
        return self.footprints

    def board_only(self, fpid, ref, x, y, side="F"):
        """A footprint that exists only on the board (no schematic symbol): holes, fiducials."""
        fp = self.load_footprint(fpid)
        fp.SetReference(ref)
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM
                         | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        self.board.Add(fp)
        if side == "B":
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        fp.SetPosition(vec(x, y))
        self.footprints[ref] = fp
        return fp

    def mounting_hole(self, x, y, fpid="MountingHole:MountingHole_2.2mm_M2", ref="H"):
        return self.board_only(fpid, ref, x, y)

    def set_origin(self, x, y):
        """Drill/place (aux) origin, used for gerber and pick-and-place coordinates."""
        ds = self.board.GetDesignSettings()
        ds.SetAuxOrigin(vec(x, y))
        ds.SetGridOrigin(vec(x, y))

    def save(self, path, fill=True):
        """Save; zone filling only works on a board loaded from disk, so reload first."""
        self.board.SetFileName(path)
        pcbnew.SaveBoard(path, self.board)
        unique_uuids(path)
        if fill:
            refill(path)


# Namespace prefix for the uuid5s that unique_uuids() assigns; projects set their own (the default keeps
# dial-me-spinner's boards byte-identical).
UUID_NAMESPACE = "dial-me-spinner"


def sexpr_end(s, i):
    """Index just past the s-expression that opens at s[i]."""
    depth = 0
    for k in range(i, len(s)):
        if s[k] == "(":
            depth += 1
        elif s[k] == ")":
            depth -= 1
            if not depth:
                return k + 1
    raise ValueError("unbalanced s-expression")


def stackup_sexpr(items, finish="ENIG", loss_tangent=0.02):
    """The (stackup ...) block for `items`: (name, type, thickness mm | None, material | None, er | None), top to
    bottom, as KiCad writes it in (setup). Dielectrics carry `loss_tangent`."""
    out = ["\t\t(stackup"]
    for name, typ, t, mat, er in items:
        s = f'\t\t\t(layer "{name}"\n\t\t\t\t(type "{typ}")'
        if t is not None:
            s += f"\n\t\t\t\t(thickness {t:g})"
        if mat is not None:
            s += f'\n\t\t\t\t(material "{mat}")'
        if er is not None:
            s += f"\n\t\t\t\t(epsilon_r {er:g})"
            if typ in ("prepreg", "core"):
                s += f"\n\t\t\t\t(loss_tangent {loss_tangent:g})"
        out.append(s + "\n\t\t\t)")
    out.append(f'\t\t\t(copper_finish "{finish}")\n\t\t\t(dielectric_constraints no)\n\t\t)')
    return "\n".join(out)


def stackup_copper(items):
    """The copper layer names of a stack-up list, top to bottom."""
    return [name for name, typ, *_ in items if typ == "copper"]


def apply_stackup(path, items, finish="ENIG", loss_tangent=0.02):
    """Write the fab stack-up into the board file's (setup), replacing any stack there, and set the board thickness
    to the stack's total. pcbnew keeps it through later loads and saves. The stack's copper layers must be the
    board's. Returns the total thickness in mm."""
    with open(path, encoding="utf-8") as f:
        s = f.read()
    want = stackup_copper(items)
    have = re.findall(r'\(\d+ "([FB]\.Cu|In\d+\.Cu)" (?:signal|power|mixed|jumper)', s)
    if have and sorted(want) != sorted(have):
        raise ValueError(f"stack-up copper {want} does not match the board's copper layers {have}")
    i = s.find("(setup")
    if i < 0:
        raise RuntimeError("no (setup) in " + path)
    j = s.find("(stackup", i)
    end = sexpr_end(s, i)
    block = stackup_sexpr(items, finish, loss_tangent)
    if 0 <= j < end:                                   # replace an existing one
        s = s[:j].rstrip(" \t") + block.lstrip("\t") + s[sexpr_end(s, j):]
    else:
        nl = s.index("\n", i)
        s = s[:nl + 1] + block + "\n" + s[nl + 1:]
    total = sum(t for _, _, t, _, _ in items if t)
    s = re.sub(r"\(general\s*\(thickness [0-9.]+\)", f"(general\n\t\t(thickness {total:g})", s, count=1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)
    return total


def set_plane_layers(path, names):
    """Mark inner copper layers (`names`, e.g. ["In1.Cu"]) as KiCad "power" layers in the board file, so the
    Specctra export tells Freerouting they are planes and it keeps tracks off them."""
    with open(path, encoding="utf-8") as f:
        s = f.read()
    for name in names:
        esc = re.escape(name)
        s, n = re.subn(r'\((\d+) "' + esc + r'" signal\)', r'(\1 "' + name + r'" power)', s)
        if not n and f'"{name}" power' not in s:
            raise RuntimeError(f"{name} layer entry not found: the plane would be routed as a signal layer")
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)


KICAD_PRO_TEMPLATE = "/usr/share/kicad/template/kicad.kicad_pro"


def write_project_rules(pro, **rules):
    """Merge board design rules (the keys of the project's board.design_settings.rules, e.g. min_track_width=0.1,
    min_clearance=0.1, min_via_diameter=0.4, min_through_hole_diameter=0.2) into the project file. KiCad 10's DRC
    reads them from the .kicad_pro, not the board. A missing project file starts from KiCad's template."""
    src = pro if os.path.exists(pro) else KICAD_PRO_TEMPLATE
    with open(src, encoding="utf-8") as f:
        d = json.load(f)
    if src != pro:
        d.setdefault("meta", {})["filename"] = os.path.basename(pro)
    r = d.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
    r.update(rules)
    with open(pro, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
        f.write("\n")


def write_project_netclasses(pro, spec):
    """Put the net classes of `spec` into the project file (KiCad 10 keeps them there, and pcbnew's SaveBoard does
    not write the project of a board built in memory), replacing the classes of those names and every net pattern.
    `spec` rows: (name, nets, track, clearance, via, drill, dp), dp None or (width, gap[, via_gap]). A row named
    "Default" sets the default class (its nets are ignored)."""
    with open(pro, encoding="utf-8") as f:
        d = json.load(f)
    ns = d.setdefault("net_settings", {})
    classes = ns.setdefault("classes", [])
    base = dict(next((c for c in classes if c.get("name") == "Default"), {}))
    for name, nets_, track, c, via, drill, dp in spec:
        e = next((x for x in classes if x.get("name") == name), None)
        if e is None:
            e = dict(base)
            classes.append(e)
        e.update({"name": name, "track_width": track, "clearance": c, "via_diameter": via, "via_drill": drill})
        if dp:
            e.update({"diff_pair_width": dp[0], "diff_pair_gap": dp[1]})
            if len(dp) > 2 and dp[2] is not None:
                e["diff_pair_via_gap"] = dp[2]
    ns["netclass_patterns"] = [{"netclass": name, "pattern": n} for name, nets_, *_ in spec if name != "Default"
                               for n in sorted(nets_)]
    with open(pro, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
        f.write("\n")


def unique_uuids(path):
    """Give every repeated UUID in a saved board a fresh one. Footprints copied from a library keep the library's
    pad and graphic UUIDs, so every 0402 shares its pad UUIDs with every other; KiCad's DRC report then resolves a
    violating pad to the wrong part. Deterministic (uuid5 of the reference and position in the file)."""
    import uuid as _uuid
    lines = open(path).read().split("\n")
    seen, ref, changed = set(), "", 0
    for i, ln in enumerate(lines):
        st = ln.lstrip()
        if st.startswith('(property "Reference" "'):
            ref = st.split('"')[3]
        elif st.startswith('(uuid "'):
            u = st.split('"')[1]
            if u in seen:
                nu = str(_uuid.uuid5(_uuid.NAMESPACE_URL, f"{UUID_NAMESPACE}/{os.path.basename(path)}/{ref}/{i}"))
                lines[i] = ln.replace(u, nu)
                u = nu
                changed += 1
            seen.add(u)
    if changed:
        with open(path, "w") as f:
            f.write("\n".join(lines))
    return changed


def refill(path):
    b = pcbnew.LoadBoard(path)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(path, b)
    return b


def export_dsn(pcb_path, dsn_path):
    """Specctra DSN for Freerouting.  KiCad exports every rule area as a full keepout, so the pour-only ones (no copper
    pour, tracks/vias/pads allowed, e.g. the antenna and magnet-track pour bands) are dropped from the in-memory board
    first; otherwise the router may not run tracks through them or reach pads inside them.  The file is not saved."""
    b = pcbnew.LoadBoard(pcb_path)
    for z in list(b.Zones()):
        if z.GetIsRuleArea() and z.GetDoNotAllowZoneFills() and not (
                z.GetDoNotAllowTracks() or z.GetDoNotAllowVias() or z.GetDoNotAllowPads()):
            b.Delete(z)
    if not pcbnew.ExportSpecctraDSN(b, dsn_path):
        raise RuntimeError("DSN export failed")


def import_ses(pcb_path, ses_path, out_path=None):
    b = pcbnew.LoadBoard(pcb_path)
    if not pcbnew.ImportSpecctraSES(b, ses_path):
        raise RuntimeError("SES import failed")
    dedupe_tracks(b)
    trim_dangling(b)
    out_path = out_path or pcb_path
    pcbnew.SaveBoard(out_path, b)
    refill(out_path)


def trim_dangling(b, tol=2000):
    """Cut a segment's open end back to the last T-junction on it (the router often joins a pre-routed
    stub part-way along instead of at its end). Locked (pre-routed) copper is never cut."""
    segs = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    trimmed = 0
    for t in segs:
        if t.IsLocked():
            continue
        for end in ("start", "end"):
            p = t.GetStart() if end == "start" else t.GetEnd()
            q = t.GetEnd() if end == "start" else t.GetStart()
            net, layer = t.GetNetCode(), t.GetLayer()
            joined = any(o is not t and o.GetNetCode() == net and o.GetLayer() == layer and
                         ((o.GetStart() - p).EuclideanNorm() < tol or (o.GetEnd() - p).EuclideanNorm() < tol)
                         for o in segs)
            joined = joined or any(v.GetNetCode() == net and (v.GetStart() - p).EuclideanNorm() < tol for v in vias)
            # an end that lands on the body of another same-net segment is a T-junction, connected (the caliper's
            # inner electrode guard ends on the guard ring's sides and was being cut back to the nearest via)
            joined = joined or any(o is not t and o.GetNetCode() == net and o.GetLayer() == layer and
                                   pcbnew.SEG(o.GetStart(), o.GetEnd()).Distance(p) <= o.GetWidth() // 2
                                   for o in segs)
            joined = joined or any(pad.GetNetCode() == net and pad.IsOnLayer(layer) and pad.HitTest(p, t.GetWidth() // 2)
                                   for fp in b.GetFootprints() for pad in fp.Pads())
            if joined:
                continue
            # T-junctions: other segments' ends (or vias) lying on this segment
            seg = pcbnew.SEG(p, q)
            taps = [x for o in segs if o is not t and o.GetNetCode() == net and o.GetLayer() == layer
                    for x in (o.GetStart(), o.GetEnd()) if seg.Distance(x) < tol]
            taps += [v.GetStart() for v in vias if v.GetNetCode() == net and seg.Distance(v.GetStart()) < tol]
            if not taps:
                continue
            cut = min(taps, key=lambda x: (x - p).EuclideanNorm())
            if (cut - q).EuclideanNorm() < tol:
                continue
            n = max(2, int((cut - p).EuclideanNorm() / 50000))  # never cut away a pad the removed piece touches
            piece = [pcbnew.VECTOR2I(int(p.x + (cut.x - p.x) * k / n), int(p.y + (cut.y - p.y) * k / n)) for k in range(n)]
            if any(pad.GetNetCode() == net and pad.IsOnLayer(layer) and pad.HitTest(x, t.GetWidth() // 2)
                   for fp in b.GetFootprints() for pad in fp.Pads() for x in piece):
                continue
            if end == "start":
                t.SetStart(cut)
            else:
                t.SetEnd(cut)
            trimmed += 1
    return trimmed


def _zone_has(b, net, layer, pt):
    return any(z.GetNetCode() == net and z.IsOnLayer(layer) and z.HitTestFilledArea(layer, pt)
               for z in b.Zones() if not z.GetIsRuleArea())


def _end_connected(b, t, p, segs, vias, tol=2000):
    net, layer = t.GetNetCode(), t.GetLayer()
    if any(o is not t and o.GetNetCode() == net and o.GetLayer() == layer and
           ((o.GetStart() - p).EuclideanNorm() < tol or (o.GetEnd() - p).EuclideanNorm() < tol) for o in segs):
        return True
    if any(v.GetNetCode() == net and (v.GetStart() - p).EuclideanNorm() < tol for v in vias):
        return True
    # the end cap counts: KiCad joins a track to a pad when the track's round end overlaps it, and a grid router
    # leaves ends up to half a width outside the pad edge
    if any(pad.GetNetCode() == net and pad.IsOnLayer(layer) and pad.HitTest(p, t.GetWidth() // 2)
           for fp in b.GetFootprints() for pad in fp.Pads()):
        return True
    return _zone_has(b, net, layer, p)


def remove_debris(b, tol=2000):
    """Zone-aware clean-up after routing + pour fill (run on a filled board, repeat until stable):
    unlocked segments that only retrace a locked segment (router copper laid over a locked BGA neck),
    unlocked spurs with an open end and no other copper on them, and unlocked vias that join < 2 items."""
    removed = 0
    for _ in range(10):
        segs = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
        vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
        doomed = []
        locked = [t for t in segs if t.IsLocked()]
        for t in segs:
            if t.IsLocked():
                continue
            for lk in locked:
                if lk.GetNetCode() == t.GetNetCode() and lk.GetLayer() == t.GetLayer():
                    seg = pcbnew.SEG(lk.GetStart(), lk.GetEnd())
                    if seg.Distance(t.GetStart()) < tol and seg.Distance(t.GetEnd()) < tol:
                        doomed.append(t)
                        break
        for t in segs:
            if t.IsLocked() or t in doomed:
                continue
            for p, q in ((t.GetStart(), t.GetEnd()), (t.GetEnd(), t.GetStart())):
                if _end_connected(b, t, p, segs, vias, tol):
                    continue
                seg = pcbnew.SEG(p, q)
                taps = [x for o in segs if o is not t and o.GetNetCode() == t.GetNetCode() and o.GetLayer() == t.GetLayer()
                        for x in (o.GetStart(), o.GetEnd()) if seg.Distance(x) < tol and (x - p).EuclideanNorm() > tol]
                taps += [v.GetStart() for v in vias if v.GetNetCode() == t.GetNetCode() and seg.Distance(v.GetStart()) < tol]
                if not taps and not _end_connected(b, t, q, segs, vias, tol):
                    doomed.append(t)  # floating piece
                elif not taps:
                    doomed.append(t)  # spur: one end open, nothing on it
                break
        for v in vias:
            if v.IsLocked():
                continue
            p, net = v.GetStart(), v.GetNetCode()
            n = sum(1 for o in segs if o not in doomed and o.GetNetCode() == net and
                    ((o.GetStart() - p).EuclideanNorm() < tol or (o.GetEnd() - p).EuclideanNorm() < tol))
            n += sum(1 for lay in copper_layers(b) if _zone_has(b, net, lay, p))
            if n < 2:
                doomed.append(v)
        if not doomed:
            break
        for t in doomed:
            b.Delete(t)
        removed += len(doomed)
    return removed


def dead_branch(b, seg, open_end, tol=2000):
    """The rest of the dead branch behind a dangling segment: `seg` has nothing at `open_end`; follow its other end
    through every point where exactly one more unlocked segment (and nothing else) continues, also down a via that
    joins just two segments. Stops at a branch, a T-junction, a pad, a zone of the net or locked copper. Returns
    the items after `seg` (segments and vias) that carry nothing once `seg` is gone. A rework leaves such branches
    where a re-routed net's old copper was cut (caliper slider 2026-11-10: a grid router's branch is dozens of
    0.035 mm segments, and DRC reports only the last one each run)."""
    net = seg.GetNetCode()
    segs = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == net]
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T and t.GetNetCode() == net]
    pads = [pad for fp in b.GetFootprints() for pad in fp.Pads() if pad.GetNetCode() == net]
    layers = copper_layers(b)
    uid = lambda t: t.m_Uuid.AsString()     # (two proxies of one item are not the same Python object)
    chain, cur, used = [], seg, {uid(seg)}
    pt = seg.GetEnd() if (seg.GetStart() - open_end).EuclideanNorm() < tol else seg.GetStart()
    while True:
        here = [o for o in segs if uid(o) not in used and
                ((o.GetStart() - pt).EuclideanNorm() < tol or (o.GetEnd() - pt).EuclideanNorm() < tol)]
        via = [v for v in vias if (v.GetStart() - pt).EuclideanNorm() < tol]
        on = layers if via else [cur.GetLayer()]
        here = [o for o in here if o.GetLayer() in on]
        if len(here) != 1 or len(via) > 1 or here[0].IsLocked() or any(v.IsLocked() for v in via):
            break
        if any(pad.IsOnLayer(lay) and pad.HitTest(pt, cur.GetWidth() // 2) for pad in pads for lay in on):
            break
        if any(_zone_has(b, net, lay, pt) for lay in on):
            break
        # a segment that passes through the point without ending there: a T-junction, the branch ends here
        if any(uid(o) not in used and o is not here[0] and o.GetLayer() in on and
               pcbnew.SEG(o.GetStart(), o.GetEnd()).Distance(pt) < tol for o in segs):
            break
        nxt = here[0]
        chain += via + [nxt]
        used.add(uid(nxt))
        pt = nxt.GetEnd() if (nxt.GetStart() - pt).EuclideanNorm() < tol else nxt.GetStart()
        cur = nxt
    return chain


def stitch_vias(b, net_name="GND", pitch=3.0, via=0.5, drill=0.25, clearance=0.2, spacing=1.0,
                priority=(), max_vias=400):
    """Add GND stitching vias on a grid (plus any priority points first) wherever a through via fits:
    inside the filled pour of that net on both outer layers, clear of every other-net item on every layer."""
    net = b.GetNetInfo().GetNetItem(net_name)
    if net is None:
        return 0
    code = net.GetNetCode()
    cu = copper_layers(b)
    tracks = [t for t in b.GetTracks()]
    pads = [p for fp in b.GetFootprints() for p in fp.Pads()]
    holes = [p for p in pads if p.GetDrillSize().x > 0]
    rv = MM(via / 2)
    placed = [v.GetStart() for v in tracks if v.Type() == pcbnew.PCB_VIA_T]
    bb = b.GetBoardEdgesBoundingBox()

    no_via = [z for z in b.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowVias()]

    def ok(pt):
        for z in no_via:
            if z.Outline().Collide(pt, int(rv + MM(clearance))):
                return False
        for lay in (pcbnew.F_Cu, pcbnew.B_Cu):
            ring = [pt] + [pt + pcbnew.VECTOR2I(int(rv * math.cos(a)), int(rv * math.sin(a)))
                           for a in (k * math.pi / 4 for k in range(8))]
            if not all(_zone_has(b, code, lay, q) for q in ring):
                return False
        acc = rv + MM(clearance)
        for t in tracks:
            if t.GetNetCode() != code and any(t.IsOnLayer(lay) for lay in cu) and t.HitTest(pt, acc):
                return False
        for p in pads:
            if p.GetNetCode() != code and p.HitTest(pt, acc):
                return False
            if p.GetAttribute() in (pcbnew.PAD_ATTRIB_SMD, pcbnew.PAD_ATTRIB_CONN) and p.HitTest(pt, rv + MM(0.05)):
                return False
        for p in holes:  # hole-to-hole spacing applies to every net
            if (p.GetPosition() - pt).EuclideanNorm() < MM(drill / 2 + 0.25) + p.GetDrillSize().x // 2:
                return False
        return all((q - pt).EuclideanNorm() >= MM(spacing) for q in placed)

    added = 0
    pts = [vec(x, y) for x, y in priority]
    step = MM(pitch)
    y = bb.GetY() + step // 2
    while y < bb.GetBottom():
        x = bb.GetX() + step // 2
        while x < bb.GetRight():
            pts.append(pcbnew.VECTOR2I(int(x), int(y)))
            x += step
        y += step
    for pt in pts:
        if added >= max_vias or not ok(pt):
            continue
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(pt)
        v.SetWidth(MM(via))
        v.SetDrill(MM(drill))
        v.SetNet(net)
        b.Add(v)
        placed.append(pt)
        tracks.append(v)
        added += 1
    return added


def _has_own_vias(pd):
    """The pad's footprint has plated holes of the same number inside it (a _ThermalVias exposed pad)."""
    fp = pd.GetParentFootprint()
    return fp is not None and any(q.GetNumber() == pd.GetNumber() and q.GetDrillSize().x > 0
                                  and pd.HitTest(q.GetPosition()) for q in fp.Pads())


def fanout_vias(b, net_name="GND", pads=None, via=0.5, drill=0.25, track=0.25, clearance=0.15, max_dist=2.2,
                lock=True):
    """Give each SMD pad of the net (or just `pads`) a through via with a short track on the pad's layer, so the
    pad reaches the inner plane.  A pad that already has a same-net via within reach of its own edge gets only the
    track; a pad with its own plated holes (a _ThermalVias exposed pad) is skipped.  Each candidate spot is checked
    against every other-net pad, track and via on every layer it touches,
    the via/track rule areas and hole-to-hole spacing.  Returns (pads done, pads left without a spot)."""
    net = b.GetNetInfo().GetNetItem(net_name)
    if net is None:
        return 0, []
    code = net.GetNetCode()
    cu = copper_layers(b)
    tracks = list(b.GetTracks())
    allpads = [pd for fp in b.GetFootprints() for pd in fp.Pads()]
    holes = [pd for pd in allpads if pd.GetDrillSize().x > 0]
    vias = [t for t in tracks if t.Type() == pcbnew.PCB_VIA_T]
    rules = [z for z in b.Zones() if z.GetIsRuleArea()]
    rv, hw, clr = MM(via / 2), MM(track / 2), MM(clearance)
    if pads is None:
        pads = [pd for pd in allpads if pd.GetNetCode() == code and pd.GetDrillSize().x == 0
                and (pd.IsOnLayer(pcbnew.F_Cu) or pd.IsOnLayer(pcbnew.B_Cu)) and not _has_own_vias(pd)]

    # The gap to another net's copper is the larger of `clearance` and that net's own netclass clearance: a flat
    # 0.15 mm put a GND via 0.18 mm from a track of a 0.2 mm class (DRC clearance error, caliper slider 2026-11-10).
    # (the class is looked up by name in the board's net settings, as finish_route does: KiCad 10's Python returns
    # an unwrapped object from GetEffectiveNetClass())
    netset = b.GetDesignSettings().m_NetSettings
    class_clr = {}

    def gap(item):
        name = item.GetNetClassName()
        if name not in class_clr:
            class_clr[name] = max(clr, netset.GetNetClassByName(name).GetClearance())
        return class_clr[name]

    def via_ok(pt):
        for z in rules:
            if z.GetDoNotAllowVias() and z.Outline().Collide(pt, int(rv + clr)):
                return False
        for t in tracks:
            if t.GetNetCode() != code and t.HitTest(pt, rv + gap(t)):
                return False
        for pd in allpads:
            if pd.GetNetCode() != code and any(pd.IsOnLayer(lay) for lay in cu) and pd.HitTest(pt, rv + gap(pd)):
                return False
            # no via ring on any SMD / connector pad, even of the same net: an open via in a pad wicks the solder
            if pd.GetAttribute() in (pcbnew.PAD_ATTRIB_SMD, pcbnew.PAD_ATTRIB_CONN) and pd.HitTest(pt, rv + MM(0.05)):
                return False
        for h in holes:  # drill-to-drill 0.25 mm, and via copper to a (NPTH) hole edge 0.25 mm
            if (h.GetPosition() - pt).EuclideanNorm() < max(MM(drill / 2), rv) + MM(0.25) + h.GetDrillSize().x // 2:
                return False
        for v in vias:
            if (v.GetStart() - pt).EuclideanNorm() < MM(drill / 2 + 0.25) + v.GetDrillValue() // 2:
                return False
        return True

    def seg_ok(a, c, layer, own):
        n = max(2, int((c - a).EuclideanNorm() / MM(0.05)))
        for k in range(1, n + 1):
            q = pcbnew.VECTOR2I(a.x + (c.x - a.x) * k // n, a.y + (c.y - a.y) * k // n)
            for z in rules:
                if z.GetDoNotAllowTracks() and z.IsOnLayer(layer) and z.Outline().Collide(q, int(hw + clr)):
                    return False
            for t in tracks:
                if t.GetNetCode() != code and t.IsOnLayer(layer) and t.HitTest(q, hw + gap(t)):
                    return False
            for pd in allpads:
                if pd is not own and pd.GetNetCode() != code and pd.IsOnLayer(layer) and pd.HitTest(q, hw + gap(pd)):
                    return False
        return True

    def add_track(a, c, layer):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(a)
        t.SetEnd(c)
        t.SetWidth(MM(track))
        t.SetLayer(layer)
        t.SetNet(net)
        t.SetLocked(lock)
        b.Add(t)
        tracks.append(t)

    done, left = 0, []
    for pd in pads:
        layer = pcbnew.F_Cu if pd.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
        c0 = pd.GetPosition()
        reach = max(pd.GetSize().x, pd.GetSize().y) // 2
        # an existing same-net via close by: just connect to it
        near = sorted((v for v in vias if v.GetNetCode() == code),
                      key=lambda v: (v.GetStart() - c0).EuclideanNorm())
        if near and (near[0].GetStart() - c0).EuclideanNorm() <= reach + MM(1.0):
            # the via's copper must really overlap the pad (a narrow pad's half-length is not a radius)
            touching = pd.HitTest(near[0].GetStart(), near[0].GetWidth(pcbnew.F_Cu) // 2 - MM(0.02))
            if touching or seg_ok(c0, near[0].GetStart(), layer, pd):
                if not touching:
                    add_track(c0, near[0].GetStart(), layer)
                done += 1
                continue
        found = None
        d = reach + rv + clr
        while d <= reach + MM(max_dist) and not found:
            for k in range(24):
                a = 2 * math.pi * k / 24
                pt = c0 + pcbnew.VECTOR2I(int(d * math.cos(a)), int(d * math.sin(a)))
                if via_ok(pt) and seg_ok(c0, pt, layer, pd):
                    found = pt
                    break
            d += MM(0.1)
        if not found:
            left.append(pd)
            continue
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(found)
        v.SetWidth(MM(via))
        v.SetDrill(MM(drill))
        v.SetNet(net)
        v.SetLocked(lock)
        b.Add(v)
        tracks.append(v)
        vias.append(v)
        add_track(c0, found, layer)
        done += 1
    return done, left


def exposed_pads(fp, min_size=0.8):
    """A footprint's exposed (thermal) pads: numbered copper SMD pads at least `min_size` mm on both sides with the
    package's other pads beyond them on all four sides (a QFN / DFN / PowerPAD centre pad, a module's GND pad array;
    not an end pad of a 0603, nor the paste-only windows a _ThermalVias footprint carries)."""
    pads = [pd for pd in fp.Pads() if pd.GetNumber() and pd.IsOnCopperLayer()]
    out = []
    for pd in pads:
        if pd.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
            continue
        bb = pd.GetBoundingBox()
        if min(bb.GetWidth(), bb.GetHeight()) < MM(min_size):
            continue
        others = [q.GetPosition() for q in pads if q.GetNumber() != pd.GetNumber()
                  and q.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
        if (any(p.x < bb.GetLeft() for p in others) and any(p.x > bb.GetRight() for p in others)
                and any(p.y < bb.GetTop() for p in others) and any(p.y > bb.GetBottom() for p in others)):
            out.append(pd)
    return out


def exposed_pad_vias(b, reach=1.0):
    """[(reference, pad number, net, vias)], one row per exposed pad number on the board (exposed_pads(); a module's
    GND pad array or a pad drawn on both sides is one row). `vias` counts the distinct plated holes on its net in or
    within `reach` mm of its copper: the footprint's own thermal-via pads and board vias (a fan-out via beside the pad
    counts). 0 means the pad is not tied to the planes: its heat and return current have no way down (TI's PowerPAD
    parts require the thermal land to be soldered to a stitched ground)."""
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    rows = []
    for fp in b.GetFootprints():
        by_num = {}
        for pd in exposed_pads(fp):
            by_num.setdefault(pd.GetNumber(), []).append(pd)
        for num, eps in by_num.items():
            holes = set()
            for pd in eps:
                for q in fp.Pads():
                    if q.GetNumber() == num and q.GetDrillSize().x > 0 and pd.HitTest(q.GetPosition(), MM(reach)):
                        holes.add((q.GetPosition().x, q.GetPosition().y))
                for v in vias:
                    if v.GetNetCode() == pd.GetNetCode() and pd.HitTest(v.GetPosition(), MM(reach)):
                        holes.add((v.GetPosition().x, v.GetPosition().y))
            rows.append((fp.GetReference(), num, eps[0].GetNetname(), len(holes)))
    return rows


def dedupe_tracks(b):
    """Drop exact duplicate segments/vias (a re-route of an already routed board re-imports the old wiring)."""
    seen, dup = set(), []
    # locked copper first, so of two identical items the pre-route (locked) one is kept
    for t in sorted(b.GetTracks(), key=lambda t: not t.IsLocked()):
        s, e = t.GetStart(), t.GetEnd()
        ends = tuple(sorted(((s.x, s.y), (e.x, e.y))))
        via = t.Type() == pcbnew.PCB_VIA_T
        width = (t.GetWidth(pcbnew.F_Cu), t.GetDrillValue()) if via else t.GetWidth()
        key = (t.GetClass(), t.GetLayer(), t.GetNetCode(), width, ends)
        if key in seen:
            dup.append(t)
        else:
            seen.add(key)
    for t in dup:
        b.Delete(t)
    return len(dup)
