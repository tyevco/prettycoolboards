#!/usr/bin/env python3
"""PCB layout of the KVM boards: outline, placement, scripted routing, pours, stack-up, rules and DRC.

usage (repo root, WSL, after build.py):
    $PY kvm/hardware/design/layout.py [--board bridge|bridge-hop|...] [--kicad-dir DIR]

Every board is 6-layer JLC06161H-3313 (SPEC §9): F.Cu / In1 GND / In2 / In3 / In4 GND / B.Cu, with the outer layers
0.0994 mm (3313 prepreg) over In1 / In4. The pair geometries below were solved with hwtools `sicalc solve` (2D
field solver, JLC's 0.0178 mm etch, 15 um mask) on that stack, 2026-12-02.

Status: the two bridges are laid out and routed here. The base and the modules are not laid out yet (phase 3
continues); `--board` with one of them stops with a message.

The bridge (SPEC §4) joins tab A_n to A_n and B_n to B_n. The two tabs carry the same pin order one tab pitch apart,
so on any one layer every connection would cross every other. Each net therefore climbs from its finger on the
finger's own layer (A: B.Cu, B: F.Cu) to a via, crosses to the other tab on In3 at a height no other net uses, and
drops back down the same way. A via only ever sits at its own net's height, so no via lands on another net's
crossing run. The B-side climbs jog half a pitch sideways first, which keeps them clear of the A-side vias in the
same columns. In1, In2 and In4 are solid GND, In3 and the outer layers are poured GND around the routing, and
`VLINK` (positions 1-3) runs as an arch along the top of both outer layers.
"""

from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)                                  # kvm/hardware
REPO = os.path.dirname(os.path.dirname(HW))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, HERE)

import pcbnew  # noqa: E402

import drugen  # noqa: E402
import pairroute  # noqa: E402
import pcbgen  # noqa: E402
import nets  # noqa: E402
from sheets.m_link import slot_x  # noqa: E402

pcbgen.UUID_NAMESPACE = "prettycool-kvm"
KICAD_DIR = os.path.join(HW, "kicad")
MM = pcbgen.MM

# --------------------------------------------------------------------------- stack-up and geometry
STACK_ID = "JLC06161H-3313"
# jlcpcb.com/impedance (read 2026-12-02): 1 oz outer, 0.5 oz (0.0152 mm) inner copper
STACKUP = [
    ("F.SilkS", "Top Silk Screen", None, None, None),
    ("F.Paste", "Top Solder Paste", None, None, None),
    ("F.Mask", "Top Solder Mask", 0.015, None, 3.8),
    ("F.Cu", "copper", 0.035, None, None),
    ("dielectric 1", "prepreg", 0.0994, "3313", 4.1),
    ("In1.Cu", "copper", 0.0152, None, None),
    ("dielectric 2", "core", 0.55, "FR4", 4.6),
    ("In2.Cu", "copper", 0.0152, None, None),
    ("dielectric 3", "prepreg", 0.1088, "2116", 4.16),
    ("In3.Cu", "copper", 0.0152, None, None),
    ("dielectric 4", "core", 0.55, "FR4", 4.6),
    ("In4.Cu", "copper", 0.0152, None, None),
    ("dielectric 5", "prepreg", 0.0994, "3313", 4.1),
    ("B.Cu", "copper", 0.035, None, None),
    ("B.Mask", "Bottom Solder Mask", 0.015, None, 3.8),
    ("B.Paste", "Bottom Solder Paste", None, None, None),
    ("B.SilkS", "Bottom Silk Screen", None, None, None),
]

# Pair geometry, sicalc on STACKUP (Zdiff in brackets):
#   outer microstrip, coupled:   HDMI 0.13 / 0.18 (99.9), USB 0.15 / 0.15 (91.0)
#   In3 stripline (In2 0.1088 above, In4 0.55 below), 0.45 mm pitch so a via clears its partner's run:
#                                HDMI 0.125 / 0.325 (~100: 0.12/0.35 102.1, 0.13/0.32 97.8), USB 0.15 / 0.30 (91.0)
#   outer, single-ended:         0.16 -> 50.8 ohm (the bridge's loosely coupled climbs, 2 x 50 = 100 ohm)
PAIR_OUTER = {"HDMI": (0.13, 0.18), "USB3": (0.15, 0.15), "USB2": (0.15, 0.15)}
PAIR_IN3 = {"HDMI": (0.125, 0.325), "USB3": (0.15, 0.30), "USB2": (0.15, 0.30)}
CLIMB_W = {"HDMI": 0.16, "USB3": 0.20, "USB2": 0.20}          # 50 / ~45 ohm single-ended
VIA, DRILL = 0.45, 0.25
CLR = 0.15                                                   # default clearance (JLC 6-layer: 0.09 min)


def pair_class(base):
    return dict(nets.LINK_PAIRS).get(base)


def project_dir(board, kicad_dir=KICAD_DIR):
    return os.path.join(kicad_dir, board)


def project_name(board):
    return f"prettycool-kvm-{board}"


def pcb_path(board, kicad_dir=KICAD_DIR):
    return os.path.join(project_dir(board, kicad_dir), project_name(board) + ".kicad_pcb")


# --------------------------------------------------------------------------- drawing helpers
def V(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def add_track(b, net, layer, p, q, w):
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(V(*p))
    t.SetEnd(V(*q))
    t.SetWidth(MM(w))
    t.SetLayer(b.GetLayerID(layer))
    t.SetNet(net)
    t.SetLocked(True)
    b.Add(t)
    return t


def add_path(b, net, layer, pts, w):
    for p, q in zip(pts, pts[1:]):
        if abs(p[0] - q[0]) > 1e-6 or abs(p[1] - q[1]) > 1e-6:
            add_track(b, net, layer, p, q, w)


def add_via(b, net, p, dia=VIA, drill=DRILL):
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(V(*p))
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetWidth(MM(dia))
    v.SetDrill(MM(drill))
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetNet(net)
    v.SetLocked(True)
    b.Add(v)
    return v


def edge_line(b, p, q):
    s = pcbnew.PCB_SHAPE(b)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(V(*p))
    s.SetEnd(V(*q))
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetWidth(MM(0.05))
    b.Add(s)


def bumps(pts_a, pts_b, extra, h_max, normal):
    """The straight run a->b with 45-degree trapezoid bumps toward unit vector `normal`, adding `extra` mm."""
    seg = math.dist(pts_a, pts_b)
    per_h = 2 * math.sqrt(2) - 2                    # length added per mm of bump height
    count = max(1, math.ceil(extra / (per_h * h_max)))
    h = extra / (per_h * count)
    flat = 0.3
    w = 2 * h + flat
    if (2 * count - 1) * w > seg:
        raise ValueError(f"{extra:.2f} mm of bumps do not fit in {seg:.2f} mm")
    d = ((pts_b[0] - pts_a[0]) / seg, (pts_b[1] - pts_a[1]) / seg)
    n = normal
    start = (seg - (2 * count - 1) * w) / 2
    out = [pts_a]
    for i in range(count):
        u0 = start + 2 * i * w
        for u, v in ((0, 0), (h, h), (h + flat, h), (w, 0)):
            out.append((pts_a[0] + d[0] * (u0 + u) + n[0] * v, pts_a[1] + d[1] * (u0 + u) + n[1] * v))
    out.append(pts_b)
    return out


def zone(b, net, layer, pts, priority=0, clearance=CLR, min_width=0.15, thermal=False, island_keep=False):
    z = pcbnew.ZONE(b)
    z.SetLayer(b.GetLayerID(layer))
    z.SetNet(net)
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(MM(clearance))
    z.SetMinThickness(MM(min_width))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_NEVER if island_keep else pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline()
    o.NewOutline()
    for x, y in pts:
        o.Append(MM(x), MM(y))
    b.Add(z)
    return z


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# --------------------------------------------------------------------------- the bridges
# Tab pitch: the distance from one board's downstream slot (J71, J90) position 1 to the next board's upstream slot
# (J70) position 1. SPEC §10: J70's position 1 is 4.5 mm from the board's left edge, J71/J90's 54.5 mm from the
# right edge, and neighbouring boards' edges are 5.0 mm apart in their cases (2 x (2.0 wall + 0.5 clearance)).
LINK_EDGE_UP = 4.5
LINK_EDGE_DN = 54.5
BOARD_GAP = 5.0
BRIDGE_PITCH = LINK_EDGE_DN + BOARD_GAP + LINK_EDGE_UP        # 64.0
# the hop emulator: the boards lie on the bench 200 mm further apart, so every crossing run is 200 mm longer
HOP_EXTRA = 200.0
BRIDGES = {"bridge": BRIDGE_PITCH, "bridge-hop": BRIDGE_PITCH + HOP_EXTRA}

X0, Y0 = 20.0, 60.0                 # tab 1 (J1) footprint origin: position 1, on the finger centre line
FINGER_TOP = -2.15                  # finger pads span -2.15 .. +2.15 about the origin; the card edge is at +3.45
TAB_SHOULDER = -4.95                # the footprint's Edge.Cuts: tab sides from here down to the edge
STUB_IN = -1.6                      # climbs start inside the finger, 0.55 below its top
JOG_Y0, JOG_Y1 = -2.45, -2.95       # B-side climbs jog half a pitch between these heights
GND_VIA_Y = -2.95                   # GND fingers' vias (where both sides of a position are GND)
GND_VIA_Y_HIGH = -3.55              # an A-side GND finger whose B-side neighbour climbs here: above the jog
CLIMB_BUMP_FROM = -3.6              # deskew bumps on a climb sit above here (clear of the jog and the GND vias)
LANE0 = -5.75                       # the lowest crossing run (clear of the 8.4 mm recess between the tabs)
PAIR_PITCH = 0.45                   # P to N on In3
LANE_GAP_PAIR = 1.30                # a pair to the next lane: room for a row of GND stitching vias between
LANE_GAP_SINGLE = 0.60              # between two low-speed lanes
SINGLE_W = 0.12
POWER_W = 0.40
# B-side climbs: which way each signal position jogs (half a pitch), so no two share a column and none lands on an
# A-side via column. Pairs: P left, N right.
B_JOG = {5: -0.5, 6: -0.5, 8: -0.5, 9: 0.5, 10: 0.5}


def side_nets():
    """Per side: signal position -> net, from nets.LINK_PINS."""
    out = {"A": {}, "B": {}}
    for pad, net in nets.LINK_PINS.items():
        out[pad[0]][int(pad[1:])] = net
    return out


def short(name):
    """A net's name without its sheet path (the bridge's nets are local: '/Bridge: .../H1_D0_P')."""
    return name.rsplit("/", 1)[-1]


def lanes():
    """The crossing runs, bottom up: (kind, side, [(pos, net), ...], class). Pairs first, each head's four lanes
    together (their lengths differ only by their own climbs: 3 x 2 x (PAIR_PITCH + LANE_GAP_PAIR) = 10.5 mm), then
    the USB pairs, then the low-speed nets."""
    sn = side_nets()
    pairs = {"A": [], "B": []}
    singles = []
    for side in "AB":
        for pos, net in sorted(sn[side].items()):
            if net in ("GND", "VLINK"):
                continue
            if net.endswith("_P") and pair_class(net[:-2]):
                pairs[side].append([(pos, net), (pos + 1, net[:-2] + "_N")])
            elif net.endswith("_N") and pair_class(net[:-2]):
                continue
            else:
                singles.append(("single", side, [(pos, net)], None))
    def rank(item):
        side, members = item
        base = members[0][1][:-2]
        return (0 if base.startswith(("H1_", "H2_")) else 1, base[:2] if base.startswith("H") else "", side, base)
    allp = sorted([(s, m) for s in "AB" for m in pairs[s]], key=rank)
    return [("pair", s, m, pair_class(m[0][1][:-2])) for s, m in allp] + singles


def bridge_layout(pitch):
    """Heights (y relative to the finger centre line) of every lane: a list of (lane, y_upper, y_lower)."""
    y = LANE0
    prev = None
    rows = []
    for ln in lanes():
        if prev is not None:
            y -= LANE_GAP_PAIR if "pair" in (prev, ln[0]) else LANE_GAP_SINGLE
        lower = y
        upper = y - PAIR_PITCH if ln[0] == "pair" else y
        rows.append((ln, upper, lower))
        y = upper
        prev = ln[0]
    return rows


def build_bridge(board, kicad_dir):
    pitch = BRIDGES[board]
    pdir = project_dir(board, kicad_dir)
    comps, nets_ = pcbgen.load_netlist(os.path.join(pdir, project_name(board) + ".net"))
    bb = pcbgen.BoardBuilder(6)
    bb.rules(track=SINGLE_W, clearance=CLR, via=VIA, via_drill=DRILL, edge=0.3)
    bb.set_origin(X0 - 0.65, Y0 + 3.45)
    bb.place_from_netlist(comps, nets_, {"J1": (X0, Y0, 0.0, "F"), "J2": (X0 + pitch, Y0, 0.0, "F")})
    for ref in ("J1", "J2"):
        bb.footprints[ref].SetLocked(True)
    b = bb.board
    rows = bridge_layout(pitch)
    top_lane = min(u for _, u, _ in rows)
    y_top = top_lane - 4.5                                   # the VLINK arch and the edge above the lanes
    xr = X0 + pitch + 50.65
    # outline: up the left tab side, along the top, down the right; the recess between the tabs at the shoulder
    edge_line(b, (X0 - 0.65, Y0 + TAB_SHOULDER), (X0 - 0.65, Y0 + y_top))
    edge_line(b, (X0 - 0.65, Y0 + y_top), (xr, Y0 + y_top))
    edge_line(b, (xr, Y0 + y_top), (xr, Y0 + TAB_SHOULDER))
    edge_line(b, (X0 + 50.65, Y0 + TAB_SHOULDER), (X0 + pitch - 0.65, Y0 + TAB_SHOULDER))

    full = {short(n): n for n in nets_}            # the bridge's nets are local to its sheet: '/Bridge: .../SCL'

    def net(name):
        if name not in full:
            raise KeyError(f"{name} is not a net of {board}")
        return bb.net(full[name])
    tabs = (X0, X0 + pitch)

    def climb(side, pos, xt, y_via, w, jog, extra=0.0):
        """The finger -> via climb on the finger's layer; returns the via's x. `extra`: mm of deskew, one bump
        toward +x (away from the pair's P climb) on the straight part above the jog."""
        layer = "B.Cu" if side == "A" else "F.Cu"
        x = xt + slot_x(pos)
        n = net(nets.LINK_PINS[f"{side}{pos}"])
        xj = x + (jog if side == "B" else 0.0)
        head = [(x, Y0 + STUB_IN)] + ([(x, Y0 + JOG_Y0), (xj, Y0 + JOG_Y1)] if side == "B" else [])
        a, z = (xj, Y0 + CLIMB_BUMP_FROM), (xj, Y0 + y_via)
        mid = bumps(a, z, extra, 0.6, (1.0, 0.0)) if extra else [a, z]
        add_path(b, n, layer, head + mid, w)
        return xj

    report = []
    for (kind, side, members, cls), upper, lower in rows:
        if kind == "single":
            (pos, name), = members
            jog = B_JOG.get(pos, 0.0)
            xs = [climb(side, pos, xt, upper, SINGLE_W, jog) for xt in tabs]
            n = net(name)
            for x in xs:
                add_via(b, n, (x, Y0 + upper))
            add_path(b, n, "In3.Cu", [(xs[0], Y0 + upper), (xs[1], Y0 + upper)], SINGLE_W)
            continue
        (pp, pn), (np_, nn) = members
        w_in, _gap = PAIR_IN3[cls]
        cw = CLIMB_W[cls]
        # P crosses on the upper height, N on the lower, so each of N's climbs is PAIR_PITCH shorter: it gets
        # the difference back as one bump on the climb (the climbs are uncoupled anyway; In3 stays coupled)
        xp = [climb(side, pp, xt, upper, cw, -0.5) for xt in tabs]
        xn = [climb(side, np_, xt, lower, cw, 0.5, extra=PAIR_PITCH) for xt in tabs]
        P, N = net(pn), net(nn)
        for x in xp:
            add_via(b, P, (x, Y0 + upper))
        for x in xn:
            add_via(b, N, (x, Y0 + lower))
        add_path(b, P, "In3.Cu", [(xp[0], Y0 + upper), (xp[1], Y0 + upper)], w_in)
        add_path(b, N, "In3.Cu", [(xn[0], Y0 + lower), (xn[1], Y0 + lower)], w_in)
        report.append((P.GetNetname()[:-2], cls))

    # GND fingers: a via above the finger where both sides of the position are GND (or the A side's, above the
    # B-side neighbour's jog); every GND finger gets a stub up into its layer's pour
    sn = side_nets()
    for xt in tabs:
        for pos in range(1, 50):
            a, bn = sn["A"][pos], sn["B"][pos]
            x = xt + slot_x(pos)
            g = net("GND")
            if a == "GND" and bn == "GND":
                add_path(b, g, "B.Cu", [(x, Y0 + STUB_IN), (x, Y0 + GND_VIA_Y)], 0.3)
                add_path(b, g, "F.Cu", [(x, Y0 + STUB_IN), (x, Y0 + GND_VIA_Y)], 0.3)
                add_via(b, g, (x, Y0 + GND_VIA_Y))
            elif a == "GND":
                add_path(b, g, "B.Cu", [(x, Y0 + STUB_IN), (x, Y0 + GND_VIA_Y_HIGH)], 0.3)
                add_via(b, g, (x, Y0 + GND_VIA_Y_HIGH))
            elif bn == "GND":
                add_path(b, g, "F.Cu", [(x, Y0 + STUB_IN), (x, Y0 + JOG_Y0)], 0.25)
                if sn["B"].get(pos - 1) != "GND" and sn["B"].get(pos + 1) != "GND":
                    # both B-side neighbours climb, and the A side's climb and via seal the F.Cu strip between
                    # them: a via in the free half column beside the finger (B7: x 5.5, 0.5 from A6 / A7)
                    used = {xt + slot_x(q) + B_JOG.get(q, 0.0) for q in (pos - 1, pos + 1)}
                    xv = next(c for c in (x - 0.5, x + 0.5) if all(abs(c - u) > 0.9 for u in used))
                    add_path(b, g, "F.Cu", [(x, Y0 + JOG_Y0), (xv, Y0 + JOG_Y1)], 0.25)
                    add_via(b, g, (xv, Y0 + JOG_Y1))
    # VLINK: positions 1-3 of both sides, an arch on each outer layer, stitched together along the top
    vl = net("VLINK")
    # the arch runs to the top and left edges, so no GND sliver is cut off above or beside it
    y_arch0, y_arch1 = Y0 + y_top, Y0 + top_lane - 1.0
    for layer in ("F.Cu", "B.Cu"):
        x2l, x2r = X0 + pitch - 0.2, X0 + pitch + 2.4
        pts = [(X0 - 0.65, Y0 - 1.0), (X0 - 0.65, y_arch0), (x2r, y_arch0), (x2r, Y0 - 1.0), (x2l, Y0 - 1.0),
               (x2l, y_arch1), (X0 + 2.4, y_arch1), (X0 + 2.4, Y0 - 1.0)]
        zone(b, vl, layer, pts, priority=2, clearance=0.2)
        for xt in tabs:
            for pos in (1, 2, 3):
                x = xt + slot_x(pos)
                add_path(b, vl, layer, [(x, Y0 + STUB_IN), (x, Y0 - 3.4)], 0.5)
    for k in range(int((pitch - 2.0) / 4.0)):
        add_via(b, vl, (X0 + 1.5 + 4.0 * k, (y_arch0 + y_arch1) / 2), 0.6, 0.3)
    # GND: solid In1 / In2 / In4, poured In3 and outer layers (not over the fingers or into the edge bevel)
    gnd = net("GND")
    whole_in = rect(X0 - 0.65, Y0 + y_top, xr, Y0 + 1.4)
    outer = rect(X0 - 0.65, Y0 + y_top, xr, Y0 - 2.4)
    for layer in ("In1.Cu", "In2.Cu", "In4.Cu", "In3.Cu"):
        zone(b, gnd, layer, whole_in, priority=0)
    for layer in ("F.Cu", "B.Cu"):
        zone(b, gnd, layer, outer, priority=0)
    # the tabs' area between the shoulders is not board: keep the planes' outline inside the real outline
    bb.board.SetCopperLayerCount(6)
    netclasses_spec = bridge_netclasses(b)
    out = pcb_path(board, kicad_dir)
    write_project(out, netclasses_spec)
    bb.save(out)
    pcbgen.apply_stackup(out, STACKUP)
    b = pcbnew.LoadBoard(out)
    n_st = pcbgen.stitch_vias(b, "GND", pitch=1.5, via=VIA, drill=DRILL, clearance=CLR, spacing=1.0, max_vias=3000)
    pcbnew.SaveBoard(out, b)
    pcbgen.unique_uuids(out)
    pcbgen.refill(out)
    write_rules(board, out, report)
    rep, problems = pair_report(board, out, report)
    for p_ in problems:
        print(f"[{board}] PAIR: {p_}")
    if problems:
        raise SystemExit(f"[{board}] {len(problems)} pair problems, see {rep}")
    print(f"[{board}] tab pitch {pitch:.1f} mm, {len(rows)} crossing runs, board height "
          f"{3.45 - y_top:.1f} mm, {n_st} GND stitching vias")
    return out


# JLC 6-layer minimums are 0.09 mm track / space and 0.15 mm drill (jlcpcb.com/capabilities); the boards keep a
# margin above them
PROJECT_RULES = dict(min_track_width=0.1, min_clearance=0.1, min_via_diameter=0.4, min_through_hole_diameter=0.2,
                     min_via_annular_width=0.1, min_copper_edge_clearance=0.3, min_hole_clearance=0.2,
                     min_hole_to_hole=0.25)


def write_project(pcb, spec):
    """Design rules and net classes into the project file (KiCad 10 reads both from the .kicad_pro)."""
    pro = pcb.replace(".kicad_pcb", ".kicad_pro")
    pcbgen.write_project_rules(pro, **PROJECT_RULES)
    pcbgen.write_project_netclasses(pro, [("Default", [], SINGLE_W, CLR, VIA, DRILL, None)] + spec)


def bridge_netclasses(b):
    """Net classes for the bridge: the pairs as diff-pair classes at their In3 geometry (KiCad's pair rules see the
    crossing runs; the loosely coupled climbs are allowed by the uncoupled-length rule in write_rules)."""
    allnets = [str(n) for n in b.GetNetsByName().keys() if str(n)]
    spec = []
    for cls in ("HDMI", "USB3", "USB2"):
        members = [n for n in allnets if short(n)[-2:] in ("_P", "_N") and pair_class(short(n)[:-2]) == cls]
        w, g = PAIR_IN3[cls]
        spec.append((cls, members, w, CLR, VIA, DRILL, (w, g)))
    spec.append(("Power", [n for n in allnets if short(n) == "VLINK"], POWER_W, 0.2, 0.6, 0.3, None))
    spec.append(("Ground", [n for n in allnets if short(n) == "GND"], 0.3, CLR, VIA, DRILL, None))
    ns = b.GetDesignSettings().m_NetSettings
    ns.ClearNetclassPatternAssignments()
    for name, members, track, c, via, drill, dp in spec:
        nc = pcbnew.NETCLASS(name)
        nc.SetTrackWidth(MM(track))
        nc.SetClearance(MM(c))
        nc.SetViaDiameter(MM(via))
        nc.SetViaDrill(MM(drill))
        if dp:
            nc.SetDiffPairWidth(MM(dp[0]))
            nc.SetDiffPairGap(MM(dp[1]))
        ns.SetNetclass(name, nc)
        for m in members:
            ns.SetNetclassPatternAssignment(m, name)
    return [s for s in spec if s[1]]


# mm per pair, both tabs: the climbs are two separate 50 ohm lines by design (KiCad counts the B side's, 1.84 mm
# apart, as uncoupled); the budget is the longest pair's (SS_RX, 44.6 mm) plus margin, so a lane order or height
# change that makes the climbs longer trips it
CLIMB_UNCOUPLED_MAX = 48.0
VIA_SPAN_MAX = 0.85         # mm: KiCad adds each via's run through the stack to a net's length (F.Cu -> In3: 0.83)
HEAD_SPREAD_MAX = 11.0      # mm: a head's four lanes on a bridge (10.5 mm by construction, see lanes())


def write_rules(board, pcb, pairs):
    """The board's .kicad_dru (drugen's notes on what KiCad can check): per pair one gap window that spans the In3
    run and the loose climbs, the within-pair skew and the uncoupled length; per head a length window as wide as the
    allowed spread of its lanes. The exact In3 coupling is checked by pair_report(). `pairs`: (full base, class)."""
    b = pcbnew.LoadBoard(pcb)
    rules = []
    for base, cls in pairs:
        w, g = PAIR_IN3[cls]
        cw = CLIMB_W[cls]
        # In3: g; the climbs: 1.0 - cw (A side) to 2.0 - cw (B side) apart, plus N's deskew bump (0.6 max)
        rules.append(drugen.pair(short(base), f"{base}_*", gap=(g - 0.02, None, 2.0 - cw + 0.6),
                                 uncoupled_max=CLIMB_UNCOUPLED_MAX, skew_max=0.05))
    for h in ("H1", "H2"):
        members = [f"{base}_{pol}" for base, _ in pairs if short(base).startswith(h + "_") for pol in "PN"]
        lo = min(pairroute.net_length(b, m) for m in members)
        # lo: track only; KiCad's lengths add the two vias' stack runs (the same for every lane of a head)
        rules.append(drugen.length(f"{h} lanes", members, lo=lo - 0.5, hi=lo + HEAD_SPREAD_MAX + 2 * VIA_SPAN_MAX))
    drugen.write(pcb.replace(".kicad_pcb", ".kicad_dru"), rules)


def pair_report(board, pcb, pairs):
    """Measure every pair on the saved board: P / N length and skew, the outer (climb) length, and the P-N spacing
    of the In3 runs (every In3 segment of P against the parallel In3 segment of N). Written next to the board as
    <project>-pairs.md; returns a list of problems (In3 gap off by more than 5 um, skew over 0.05 mm)."""
    b = pcbnew.LoadBoard(pcb)
    TO = pcbnew.ToMM

    def segs(name, layer):
        return [t for t in b.GetTracks() if t.GetNetname() == name and t.Type() == pcbnew.PCB_TRACE_T
                and b.GetLayerName(t.GetLayer()) == layer]

    rows, problems, heads = [], [], {}
    for base, cls in pairs:
        pn, nn = base + "_P", base + "_N"
        lp, ln = pairroute.net_length(b, pn), pairroute.net_length(b, nn)
        w, g = PAIR_IN3[cls]
        gaps = []
        for sp in segs(pn, "In3.Cu"):
            for sn in segs(nn, "In3.Cu"):
                (ax, ay), (bx, by) = [(TO(v.x), TO(v.y)) for v in (sp.GetStart(), sp.GetEnd())]
                (cx, cy), (dx, dy) = [(TO(v.x), TO(v.y)) for v in (sn.GetStart(), sn.GetEnd())]
                if abs(ay - by) < 1e-6 and abs(cy - dy) < 1e-6:      # both horizontal: overlapping span?
                    lo, hi = max(min(ax, bx), min(cx, dx)), min(max(ax, bx), max(cx, dx))
                    if hi - lo > 1.0:
                        gaps.append(abs(ay - cy) - (sp.GetWidth() + sn.GetWidth()) / 2 / 1e6)
        outer = sum(pcbnew.ToMM(t.GetLength()) for t in b.GetTracks() if t.GetNetname() in (pn, nn)
                    and t.Type() == pcbnew.PCB_TRACE_T and b.GetLayerName(t.GetLayer()) in ("F.Cu", "B.Cu")) / 2
        gmin, gmax = (min(gaps), max(gaps)) if gaps else (float("nan"), float("nan"))
        rows.append((short(base), cls, lp, ln, lp - ln, outer, gmin, gmax))
        if not gaps or abs(gmin - g) > 0.005 or abs(gmax - g) > 0.005:
            problems.append(f"{short(base)}: In3 gap {gmin:.3f}..{gmax:.3f}, want {g}")
        if abs(lp - ln) > 0.05:
            problems.append(f"{short(base)}: skew {lp - ln:.3f} mm")
        if short(base)[:2] in ("H1", "H2"):
            heads.setdefault(short(base)[:2], []).append((lp + ln) / 2)
    out = pcb.replace(".kicad_pcb", "-pairs.md")
    lines = [f"# {project_name(board)}: pair report", "",
             "Generated by layout.py from the routed board. In3 gap: the P-N edge spacing of the coupled crossing "
             f"runs (target: HDMI {PAIR_IN3['HDMI'][1]} mm, USB {PAIR_IN3['USB3'][1]} mm). Climbs: per net, the "
             "loosely coupled outer-layer length (2 x 50 ohm).", "",
             "| Pair | Class | P mm | N mm | Skew mm | Climbs mm | In3 gap mm |", "|---|---|---|---|---|---|---|"]
    for s, cls, lp, ln, sk, outer, gmin, gmax in rows:
        lines.append(f"| {s} | {cls} | {lp:.2f} | {ln:.2f} | {sk:.3f} | {outer:.2f} | {gmin:.3f}..{gmax:.3f} |")
    lines += ["", "| Head | Lane spread mm |", "|---|---|"]
    lines += [f"| {h} | {max(v) - min(v):.2f} |" for h, v in sorted(heads.items())]
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return out, problems


# --------------------------------------------------------------------------- DRC
def drc(path):
    rpt = path.replace(".kicad_pcb", "-drc.rpt")
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--schematic-parity", "-o", rpt, path],
                   capture_output=True)
    errors, warnings, kind = {}, {}, None
    with open(rpt, encoding="utf-8") as f:
        for line in f:
            if line.startswith("["):
                kind = line.split("]")[0] + "]"
            elif kind and line.startswith("    ") and ("; error" in line or "; warning" in line):
                tgt = errors if "; error" in line else warnings
                tgt[kind] = tgt.get(kind, 0) + 1
                kind = None
    return rpt, errors, warnings


def build_base(board, kicad_dir):
    import pcb_base
    return pcb_base.build(board, kicad_dir)


BOARDS = {"bridge": build_bridge, "bridge-hop": build_bridge, "base": build_base}
DEFAULT = ("bridge", "bridge-hop")              # the boards a plain run lays out (the base is in progress)
NOT_YET = ("module2", "module4")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--board", action="append", help="board(s) to lay out (default: every board laid out so far)")
    ap.add_argument("--kicad-dir", default=KICAD_DIR, help="where build.py wrote the projects")
    args = ap.parse_args(argv)
    boards = args.board or list(DEFAULT)
    bad = 0
    for board in boards:
        if board in NOT_YET:
            print(f"[{board}] not laid out yet (phase 3 continues)")
            continue
        out = BOARDS[board](board, args.kicad_dir)
        rpt, errors, warnings = drc(out)
        print(f"[{board}] DRC: errors {errors or 'none'}, warnings {warnings or 'none'} -> {rpt}")
        bad += sum(errors.values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
