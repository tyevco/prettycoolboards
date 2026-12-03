"""The base board's layout: outline, placement, the high-speed pairs (pairgrid), then the rest.

Board coordinates (mm) have the rear edge at y = 0 and the left edge at x = 0; the page offset is (OX, OY). The rear
edge carries the power input, the remote jack, both monitor outputs and the link slot (J90); the front edge the four
USB-A ports; the ESP32-S3 module sits on the left edge with its antenna outward.

Placement:
* Fixed: the connectors on their edges, the two retimers, the hub, and every part that sits inline on a pair (the
  flow-through ESD arrays, the USB 3 AC caps, the USB 2 ESD), each where the pair passes.
* Corridors: the pairs' channels (slot -> retimers, retimers -> monitor connectors, slot -> hub, hub -> ports) are
  kept free of other parts, so the decoupling and support parts go to the ICs' other sides.
* The rest: next to the IC they serve (by reference range), nearest free spot.

Polarity (pairgrid's docstring): which side of a pair P is on never changes with rotation. The slot's lanes reach
the retimers' inputs with P on the wrong side whatever the placement, so those eight lanes and USB_D each take one
twist; everything else is placed so P lines up (the AC caps' P cap on the left of the in-side heading).
"""

from __future__ import annotations

import math
import os
import re

import pcbnew

import layout as L
import pcbgen
from placer import Placer

W, D = 140.0, 80.0
OX, OY = 30.0, 30.0
SLOT_Y = 6.0                                    # J90's centre line, from the rear edge (SPEC §10)
SLOT_X = W - L.LINK_EDGE_DN                     # J90 position 1
USB_Y = D - 11.8                                # USB-A origin row: the footprint's front at the board edge
# downstream port -> (connector, x of its origin)
PORTS = {1: ("J51", 106.0), 2: ("J52", 89.0), 3: ("J53", 72.0), 4: ("J54", 123.0)}


def P(x, y):
    return (OX + x, OY + y)


def fixed_parts():
    """ref: (x, y, rotation); board coordinates. Connectors sit on their edge lines (the KiCad footprints' own
    board-edge marks: HDMI 5.715 mm in front of its origin, USB-C 3.70, the jack's notch at 4.5, USB-A 11.8)."""
    f = {
        "J90": (SLOT_X, SLOT_Y, 0),
        "J101": (72.0, 5.715, 90),
        "J201": (50.0, 5.715, 90),
        "J20": (30.0, 4.5, 180),
        "J1": (11.0, 3.7, 180),
        "U10": (9.8, 52.0, 90),
        "U110": (85.0, 22.0, 180),
        "U210": (63.0, 36.0, 180),
        "U50": (117.0, 44.5, 90),
        # flow-through ESD in front of each HDMI connector: the pairs run north-south through pads 1->10, 2->9
        "D111": (68.75, 13.2, 90),
        "D112": (72.25, 13.2, 90),
        "D211": (46.75, 13.2, 90),
        "D212": (50.25, 13.2, 90),
        # the hub's upstream SuperSpeed TX AC caps, on the lane to the slot; P on the left (smaller x)
        "C500": (117.0, 30.0, 90),
        "C501": (118.0, 30.0, 90),
    }
    for n, (j, x) in PORTS.items():
        f[j] = (x, USB_Y, 0)
        # each port's column, from the receptacle inward: the USB 2 ESD between the SuperSpeed lanes, right
        # over D-/D+ (its connector-side pads 4 / 6 land above pins 2 / 3); the SuperSpeed ESD, pins 1-5 toward
        # the receptacle, the lanes fanning out from it to the SuperSpeed row; the TX AC caps above it
        f[f"D5{n}2"] = (x + 3.5, 63.0, 270)
        f[f"D5{n}1"] = (x + 3.5, 57.5, 90)
        if n in CAPS_WEST:
            f[f"C5{n}2"] = (x + 0.6, 54.0, 0)
            f[f"C5{n}3"] = (x + 0.6, 53.0, 0)
        else:
            f[f"C5{n}2"] = (x + 2.25, 54.0, 90)
            f[f"C5{n}3"] = (x + 3.25, 54.0, 90)
    return f


# Port 4 leaves the hub west of its column with TX the westmost of its three pairs, so TX would have to cross SSRX
# and D to reach caps facing north; its caps lie across, hub side west, and TX comes in from the west under the
# others (the mirror image of port 1, whose TX turns inside). P (C5n2) is the south cap: TX then turns right into
# the ESD with P on the west, on pin 10, with no twist.
CAPS_WEST = (4,)
# ports whose USB 2 pair has no way out on F.Cu: on the hub's west side it sits between SuperSpeed pairs leaving side by
# side, and port 4's is boxed in by its SSRX turning under it. It drops to In3 at its pins (drop_head).
PORT_ORDER = {4: (1, 0, 2)}         # indices into (TX, SSRX, D): port 4's TX is the outer pair of its bundle's turn
# port -> the drop's vias this far out of the pins (port 4's: inside its bundle's turn, above SSRX)
DROP_D = {2: 1.8, 3: 1.8, 4: 1.1}


FIXED = fixed_parts()

# board rectangles (x0, y0, x1, y1) the placer keeps empty: the pairs' channels
CORRIDORS = [
    (88.5, 10.5, 113.5, 25.5),      # slot -> U110 inputs
    (66.0, 14.8, 82.0, 26.0),       # U110 outputs -> ESD -> J101
    (98.0, 10.5, 113.5, 40.0),      # slot -> U210 inputs (down) ...
    (66.0, 32.5, 113.5, 40.0),      # ... and west
    (44.0, 14.8, 60.0, 40.0),       # U210 outputs -> ESD -> J201
    (113.0, 10.5, 122.0, 40.0),     # slot <-> hub upstream
    (104.0, 49.0, 132.0, 65.5),     # hub south side -> ports 1 and 4
    (70.0, 38.0, 112.4, 65.5),      # hub west side -> ports 2 and 3
]

# passives by reference range -> the IC they serve (the placer puts each next to that IC's pad on its net)
ANCHORS = [
    (range(1, 10), "U1"), (range(60, 70), "U6"), (range(70, 80), "U7"), (range(80, 90), "U8"),
    (range(10, 20), "U10"), (range(20, 30), "U10"), (range(110, 200), "U110"), (range(210, 300), "U210"),
    (range(500, 600), "U50"),
]


def refnum(ref):
    m = re.search(r"\d+", ref)
    return int(m.group()) if m else 0


def anchor_of(ref):
    n = refnum(ref)
    for rng, a in ANCHORS:
        if n in rng:
            return a
    return None


def outline(b):
    """Rectangle, with the jack's notch left to its footprint (its Edge.Cuts close the gap in the rear edge)."""
    jx = FIXED["J20"][0]
    pts = [(jx + 6.5, 0), (W, 0), (W, D), (0, D), (0, 0), (jx - 6.5, 0)]
    for p, q in zip(pts, pts[1:]):
        L.edge_line(b, P(*p), P(*q))


def thin_inner_pads(fp):
    """Through-hole pads keep copper only on the outer layers and where a track or zone connects, so pairs on In3
    can pass between the slot's and the receptacles' holes."""
    for p in fp.Pads():
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            p.SetUnconnectedLayerMode(pcbnew.UNCONNECTED_LAYER_MODE_REMOVE_EXCEPT_START_AND_END)


def orient(fp, key, toward, by_number=False, angles=(90.0, 270.0)):
    """Turn `fp` (in quarter turns about its position) so its pad `key` (a net's short name, or a pad number) points
    at `toward` (a VECTOR2I) as nearly as possible."""
    pos = fp.GetPosition()
    want = math.atan2(toward.y - pos.y, toward.x - pos.x)
    best = None
    for ang in angles:
        fp.SetOrientationDegrees(ang)
        pad = next(q for q in fp.Pads() if (q.GetNumber() if by_number else L.short(q.GetNetname())) == key)
        v = pad.GetPosition() - pos
        err = abs(math.remainder(math.atan2(v.y, v.x) - want, 2 * math.pi))
        if best is None or err < best[0]:
            best = (err, ang)
    fp.SetOrientationDegrees(best[1])


def place(board, kicad_dir):
    pdir = L.project_dir(board, kicad_dir)
    comps, nets_ = pcbgen.load_netlist(os.path.join(pdir, L.project_name(board) + ".net"))
    bb = pcbgen.BoardBuilder(6, {"kvm": os.path.join(pdir, "lib", "kvm.pretty")})
    bb.rules(track=L.SINGLE_W, clearance=L.CLR, via=L.VIA, via_drill=L.DRILL, edge=0.3)
    bb.set_origin(*P(0, 0))
    fixed = {r: P(x, y) + (rot, "F") for r, (x, y, rot) in FIXED.items()}
    far = (OX + W + 40, OY + D + 40, 0.0, "F")          # everything else starts off-board until placed
    bb.place_from_netlist(comps, nets_, fixed, default=far)
    b = bb.board
    outline(b)
    fps = bb.footprints
    for r in FIXED:
        fps[r].SetLocked(True)
    for r in ["J90"] + [j for j, _ in PORTS.values()]:
        thin_inner_pads(fps[r])
    # inline parts turn their hub-side pad toward the hub
    hub = fps["U50"].GetPosition()
    orient(fps["C500"], "HUB_TX0_P", hub)
    orient(fps["C501"], "HUB_TX0_N", hub)
    for n in PORTS:
        if n in CAPS_WEST:
            west = pcbnew.VECTOR2I(fps[f"C5{n}2"].GetPosition().x - pcbnew.FromMM(10), fps[f"C5{n}2"].GetPosition().y)
            orient(fps[f"C5{n}2"], f"HUB_TX{n}_P", west, angles=(0.0, 180.0))
            orient(fps[f"C5{n}3"], f"HUB_TX{n}_N", west, angles=(0.0, 180.0))
        else:
            orient(fps[f"C5{n}2"], f"HUB_TX{n}_P", hub)
            orient(fps[f"C5{n}3"], f"HUB_TX{n}_N", hub)

    def inside(x, y, side):
        return OX + 0.6 <= x <= OX + W - 0.6 and OY + 0.6 <= y <= OY + D - 0.6

    def corridor(box):
        x0, y0 = P(box[0], box[1])
        x1, y1 = P(box[2], box[3])
        return lambda x, y: x0 <= x <= x1 and y0 <= y <= y1
    pl = Placer(b, inside, keepouts=[("F", corridor(c)) for c in CORRIDORS],
                power_nets=("GND", "+3V3", "+1V2", "+5V", "VLINK", "+3V3_HUB", "+1V1_HUB", "VBUS_PD"))
    for r in FIXED:
        pl.mark(fps[r])
    left = sorted((r for r in fps if r not in FIXED and r in comps), key=refnum)
    ics = [r for r in left if r[0] in "UQY" or r.startswith(("L", "SW", "D"))]
    rest = [r for r in left if r not in ics]
    placed = [fps[r] for r in FIXED]
    for r in ics + rest:
        fp = fps[r]
        a = anchor_of(r)
        anchor = fps.get(a) if a and a != r and fps[a] in placed else pl.anchor_for(fp, placed)
        tx, ty = pl.target(fp, anchor) if anchor is not None else P(W / 2, D / 2)
        if not pl.place_near(fp, tx, ty, "F", max_r=30):
            print(f"[{board}] WARN: could not place {r}")
        placed.append(fp)
    return bb, comps, nets_


# --------------------------------------------------------------------------- the high-speed pairs
GEOM = {cls: ({"F.Cu": L.PAIR_OUTER[cls][0], "In3.Cu": L.PAIR_IN3[cls][0]},
              {"F.Cu": L.PAIR_OUTER[cls][1], "In3.Cu": L.PAIR_IN3[cls][1]}) for cls in ("HDMI", "USB3", "USB2")}
# P/N skew a chain may end with (mm). HDMI (6 Gb/s) and USB 3 (5 Gb/s) are matched to the router's grid; USB 2
# runs at 480 Mb/s, where 1.5 mm (~10 ps) is a few percent of the pair's skew budget: what does not fit as bumps
# on its short runs is left, and reported.
SKEW_TOL = {"HDMI": 0.0, "USB3": 0.0, "USB2": 1.5}
TMDS = ("D0", "D1", "D2", "CK")
# the TPD4E05U06's flow-through pads per lane: (P in, N in) on the retimer side, (P out, N out) on the connector side
ESD_HDMI = {"D2": (("1", "2"), ("10", "9")), "D1": (("4", "5"), ("7", "6")),
            "D0": (("1", "2"), ("10", "9")), "CK": (("4", "5"), ("7", "6"))}


def chains():
    """Every pair of the base as (name, class, ends), routed end to end in order. Ends:
    ('slot', side, base)                   the link slot's breakout (slot_head)
    ('ic', ref, base[, heading, out])      two pads of a part on base_P / base_N
    ('caps', ref_p, ref_n, in, out)        an AC-coupling cap pair, in-side pads on in_P/N, out-side on out_P/N
    ('thru', ref, base, (pi, ni), (po, no))  a flow-through ESD array: pads joined across the package
    """
    import nets
    side_of = {v: k[0] for k, v in nets.LINK_PINS.items()}
    out = []
    for h in (1, 2):
        u, j = f"U{h}10", f"J{h}01"
        for lane in TMDS:
            hb, mb = f"H{h}_{lane}", f"MON{h}_{lane}"
            d = f"D{h}1{1 if lane in ('D2', 'D1') else 2}"
            out.append((hb, "HDMI", [("slot", side_of[hb + "_P"], hb), ("ic", u, hb)]))
            out.append((mb, "HDMI", [("ic", u, mb), ("thru", d, mb) + ESD_HDMI[lane], ("ic", j, mb)]))
    out.append(("SS_TX", "USB3", [("ic", "U50", "HUB_TX0"), ("caps", "C500", "C501", "HUB_TX0", "SS_TX"),
                                  ("slot", "A", "SS_TX")]))
    out.append(("SS_RX", "USB3", [("slot", "B", "SS_RX"), ("ic", "U50", "SS_RX")]))
    out.append(("USB_D", "USB2", [("slot", "A", "USB_D"), ("ic", "U50", "USB_D")]))
    # per port TX, SSRX, then D: the USB 2 pair goes last, as it is the one that can drop to In3 (nearly empty
    # there) anywhere; routed first, its vias by the hub's pins or by the ESD wall the SuperSpeed pairs in
    for n, (j, _x) in PORTS.items():
        tx, rx, d2 = f"DS{n}_SSTX", f"DS{n}_SSRX", f"DS{n}_D"
        port = [(tx, "USB3", [("ic", "U50", f"HUB_TX{n}"), ("caps", f"C5{n}2", f"C5{n}3", f"HUB_TX{n}", tx),
                              ("thru", f"D5{n}1", tx, ("10", "9"), ("1", "2")), ("ic", j, tx)]),
                (rx, "USB3", [("ic", "U50", rx), ("thru", f"D5{n}1", rx, ("7", "6"), ("4", "5")), ("ic", j, rx)]),
                (d2, "USB2", [("drop", "U50", d2, DROP_D[n]) if n in DROP_D else ("ic", "U50", d2),
                              ("usblc6", j, f"D5{n}2", d2)])]
        out += [port[i] for i in PORT_ORDER.get(n, (0, 1, 2))]
    # routing order: a retimer's CK input sits beyond its three data inputs from the slot's lane order (the link
    # carries D0 D1 D2 CK, the TMDS181 takes D2 D1 D0 CK), so each CK lane must cross the others: it goes first,
    # while there is room. SS_RX drops straight from the slot to the hub, beside the SS_TX lane: it also goes first.
    first = ("H2_D0", "H2_D1", "H2_D2", "H2_CK", "H1_CK", "SS_RX")
    out.sort(key=lambda c: first.index(c[0]) if c[0] in first else len(first))
    return out


def slot_head(b, fps, side, base, cls):
    """The link slot's breakout for one pair, as a pairgrid Head pointing into the board (+y).
    B side: straight down on F.Cu between the B-even holes (pairgrid.escape). A side: on In3 (the slot's unused
    inner pads are removed), down between the B-odd holes beside the pair's own column, a 45-degree jog of one
    position, and on between the B-even holes."""
    import nets
    import pairgrid
    import pairroute
    w, g = GEOM[cls]
    pos = {v: k for k, v in nets.LINK_PINS.items()}
    pad = {p.GetNumber(): p for p in fps["J90"].Pads()}
    pp, pn = pad[pos[base + "_P"]], pad[pos[base + "_N"]]
    if side == "B":
        return pairgrid.escape(b, pp, pn, "F.Cu", w["F.Cu"], g["F.Cu"], heading=2, name=f"J90.{base}")
    lay = "In3.Cu"
    wi, gi = w[lay], g[lay]
    d = (wi + gi) / 2
    xp, yp = pairgrid.pad_xy(pp)            # A odd (inner row), y = slot - 1.25
    xn, yn = pairgrid.pad_xy(pn)            # A even (outer row), x + 1, y = slot - 3.25
    ys = OY + SLOT_Y
    c0, c1 = xn, xn + 1.0                   # centre between the B-odd holes, then between the B-even holes
    yj0, yj1, yh = ys + 1.8, ys + 2.8, ys + 4.6
    # N starts on the outer row, 2 mm behind P: it moves onto its line (c0 + d) between the rows and runs straight
    # down; P makes up the 2 mm with a hairpin to the west in the channel between the A and B rows (free there: the
    # neighbouring pair's lanes are 2.5 mm away), then runs east to its line beside N
    ya, yb = ys - 0.55, ys - 0.05           # the hairpin's two legs, 0.5 mm apart
    # the shared run: the centreline down c0, a 45-degree jog to c1, down c1, offset to both sides
    cl = [(c0, yb), (c0, yj0), (c1, yj1), (c1, yh)]
    west, east = sorted((pairroute.offset(cl, d), pairroute.offset(cl, -d)), key=lambda o: o[0][0])
    n_pts = [(xn, yn), (xn, yn + 0.6), (c0 + d, yn + 0.6 + (c0 + d - xn))] + east[1:]

    def p_path(s):
        head = [(xp, yp), (xp, ya), (xp - s, ya), (xp - s, yb)] if s > 0 else [(xp, yp), (xp, yb)]
        return head + west
    s = (pairroute.length(n_pts) - pairroute.length(p_path(0.0))) / 2      # the hairpin adds 2 s
    s = min(max(s, 0.0), 1.3)
    p_pts = p_path(s) if s > 0.15 else p_path(0.0)
    for p_, pts in ((pp, p_pts), (pn, n_pts)):
        pts = pairroute._dedupe(pts, 1e-6)
        for u, v in zip(pts, pts[1:]):
            pairroute._track(b, p_.GetNet(), lay, u, v, wi, True)
    extra = pairroute.length(p_pts) - pairroute.length(n_pts)
    return pairgrid.Head(lay, (c1, yh), 2, False, extra, f"J90.{base}")


def usblc6_head(b, fps, jref, dref, base, w, g):
    """A port's USB 2 lines from the receptacle through its ESD (USBLC6, turned so its pads 4 / 6 sit right over
    D- / D+ and 3 / 1 face inward) to a head on In3 pointing inward (-y): straight tracks from pins 2 / 3 up between
    the SuperSpeed row's pads, across the package between its pad columns, then vias and a neck to the pair pitch,
    under the SuperSpeed ESD. USB 2 runs at 480 Mb/s: the ~2 mm split over the first 5 mm is harmless."""
    import pairgrid
    import pairroute

    def pad(ref, num):
        return next(p for p in fps[ref].Pads() if p.GetNumber() == num)
    jp = {L.short(p.GetNetname()): p for p in fps[jref].Pads() if p.GetNetname()}
    legs = []
    for pol, (outer, inner) in (("P", ("6", "1")), ("N", ("4", "3"))):
        cpad = jp[f"{base}_{pol}"]
        po, pi = pad(dref, outer), pad(dref, inner)
        assert L.short(po.GetNetname()) == f"{base}_{pol}", (dref, outer, po.GetNetname())
        legs.append((cpad, po, pi))
    wf, wi, gi = w["F.Cu"], w["In3.Cu"], g["In3.Cu"]
    d = (wi + gi) / 2
    xs = [pairgrid.pad_xy(pi)[0] for _, _, pi in legs]
    xc = sum(xs) / 2
    y_in = pairgrid.pad_xy(legs[0][2])[1]
    yv = y_in - 1.4                                  # the vias, clear of the package's inner pads
    y2 = yv - (abs(xs[0] - xc) - d)                  # 45 degrees in to the pair pitch
    yh = y2 - 0.3
    lens = []
    for (cpad, po, pi), s in zip(legs, (1 if xs[0] > xc else -1, -1 if xs[0] > xc else 1)):
        net = cpad.GetNet()
        (xa, ya), (xo, yo), (xi, yi) = pairgrid.pad_xy(cpad), pairgrid.pad_xy(po), pairgrid.pad_xy(pi)
        f_pts = pairroute._dedupe([(xa, ya), (xa, yo + 0.9), (xo, yo), (xi, yi), (xi, yv)], 1e-6)
        for u, v in zip(f_pts, f_pts[1:]):
            pairroute._track(b, net, "F.Cu", u, v, wf, True)
        pairroute._via(b, net, (xi, yv), L.VIA, L.DRILL, True)
        i_pts = [(xi, yv), (xc + s * d, y2), (xc + s * d, yh)]
        for u, v in zip(i_pts, i_pts[1:]):
            pairroute._track(b, net, "In3.Cu", u, v, wi, True)
        lens.append(pairroute.length(f_pts) + pairroute.length(i_pts))
    # GND return via between the two signal vias' row and the package's GND pad side
    pairroute._via(b, pairroute._net(b, "GND"), (xc, yv - 0.1), L.VIA, L.DRILL, True)
    p_right = xs[0] > xc
    # heading -y (index 6): its left is -x
    return pairgrid.Head("In3.Cu", (xc, yh), 6, not p_right, lens[0] - lens[1], f"{dref}.{base}")


def drop_head(b, pp, pn, w, g, name, out=1.8):
    """A pair dropped to In3 right at its pins: F.Cu stubs straight out of the package, 45 degrees apart to the via
    pitch, vias `out` mm from the pads, and a neck to the pair pitch on In3; returns the In3 head pointing out. Used
    for the USB 2 pairs between the hub's SuperSpeed pins, which have no room to fan out on F.Cu: built before
    those pairs are routed, it leaves them a via cluster to go round instead of a wall of pins. No GND return via of
    its own: at 480 Mb/s the GND stitching around the hub (In1 to In2) carries the return."""
    import pairgrid
    import pairroute
    (xp, yp), (xn, yn) = pairgrid.pad_xy(pp), pairgrid.pad_xy(pn)
    cx, cy = (xp + xn) / 2, (yp + yn) / 2
    fc = pp.GetParentFootprint().GetPosition()
    ox, oy = cx - pcbnew.ToMM(fc.x), cy - pcbnew.ToMM(fc.y)
    u = (math.copysign(1, ox), 0.0) if abs(ox) > abs(oy) else (0.0, math.copysign(1, oy))   # out of the package
    left = (u[1], -u[0])                                # left of heading u (y down)
    wf, wi, gi = w["F.Cu"], w["In3.Cu"], g["In3.Cu"]
    lat_v = (L.VIA + L.CLR) / 2 + 0.05                  # via centres either side of the pair's axis
    d = (wi + gi) / 2

    def at(along, lat):
        return (cx + u[0] * along + left[0] * lat, cy + u[1] * along + left[1] * lat)
    lens, p_left = [], None
    for pad, (x, y) in ((pp, (xp, yp)), (pn, (xn, yn))):
        lat0 = (x - cx) * left[0] + (y - cy) * left[1]
        s = math.copysign(1, lat0)
        if pad is pp:
            p_left = s > 0
        a0 = 0.6                                        # out of the pad first
        a1 = out - 0.0
        f_pts = [(x, y), at(a0, lat0), at(a0 + abs(lat_v - abs(lat0)), s * lat_v), at(a1, s * lat_v)]
        f_pts = pairroute._dedupe(f_pts, 1e-6)
        for q, r in zip(f_pts, f_pts[1:]):
            pairroute._track(b, pad.GetNet(), "F.Cu", q, r, wf, True)
        pairroute._via(b, pad.GetNet(), f_pts[-1], L.VIA, L.DRILL, True)
        i_pts = [f_pts[-1], at(a1 + (lat_v - d), s * d), at(a1 + (lat_v - d) + 0.3, s * d)]
        for q, r in zip(i_pts, i_pts[1:]):
            pairroute._track(b, pad.GetNet(), "In3.Cu", q, r, wi, True)
        lens.append(pairroute.length(f_pts) + pairroute.length(i_pts))
    return pairgrid.Head("In3.Cu", at(out + (lat_v - d) + 0.3, 0.0), pairgrid.dir_index(u), p_left,
                         lens[0] - lens[1], name)


# temporary keepouts while some chains are routed: (polygon on the board, keep out tracks too, or only vias).
# Head 1's lanes leave the slot on In3 and run south-west under head 2's lanes to U110. Head 2's lanes keep out of
# the triangle between the slot and U110's inputs, and change layer only below the diagonal band head 1 crosses
# them in, so they drop down their corridor on F.Cu first and their twists come out staggered.
STEER = {"H2_": [([(83.0, 8.0), (98.5, 8.0), (98.5, 31.0), (83.0, 31.0)], True),
                 ([(98.5, 8.0), (116.0, 8.0), (116.0, 14.0), (98.5, 31.0)], False),
                 # and none in front of U210's inputs, where a lane's vias would block its neighbours' way in
                 ([(66.0, 30.0), (73.0, 30.0), (73.0, 41.0), (66.0, 41.0)], False)],
         # port 4's SSRX (routed before its TX, the outer pair) keeps out of TX's caps and their short way into the
         # ESD's pins 10 / 9: it runs east above the caps and comes down to pins 7 / 6 beyond them
         "DS4_SSRX": [([(PORTS[4][1] - 0.6, 52.3), (PORTS[4][1] + 3.3, 52.3), (PORTS[4][1] + 3.3, 56.7),
                        (PORTS[4][1] - 0.6, 56.7)], True)]}


def route_pairs(bb, board):
    """Each chain end becomes one head (two for a pass-through part); consecutive heads are routed by pairgrid."""
    import pairgrid
    import pairroute
    b = bb.board
    fps = bb.footprints
    pr = pairgrid.PairRouter(b, layers=("F.Cu", "In3.Cu"), grid=0.1, clearance=0.2, margin=10.0, greed=1.2,
                             bump_margin=2.0,
                             max_expand=12_000_000,
                             log=lambda m: print(f"[{board}] {m}"))
    results, failed = [], []

    def pads_on(ref, base):
        by = {}
        for p in fps[ref].Pads():
            by.setdefault(L.short(p.GetNetname()), p)
        return by[base + "_P"], by[base + "_N"]

    def pad(ref, num):
        return next(p for p in fps[ref].Pads() if p.GetNumber() == num)

    def esc(pp, pn, lay, w, g, name, **kw):
        return pairgrid.escape(b, pp, pn, lay, w[lay], g[lay], name=name, **kw)

    # the hub ends of the USB 2 pairs drop to In3 at their pins before anything else is routed near them
    drops = {}
    for _name, cls, ends in chains():
        for e in ends:
            if e[0] == "drop":
                w, g = GEOM[cls]
                pp, pn = pads_on(e[1], e[2])
                drops[e[1:3]] = drop_head(b, pp, pn, w, g, f"{e[1]}.{e[2]}", out=e[3])
    steer = []
    for name, cls, ends in chains():
        for z in steer:
            b.Remove(z)
        steer = []
        for prefix, areas in STEER.items():
            if name.startswith(prefix):
                for poly, tracks in areas:
                    pts = [P(x, y) for x, y in poly]
                    steer.append(bb.keepout([pcbnew.F_Cu, b.GetLayerID("In3.Cu")], pts, tracks=tracks,
                                            name="PAIR_STEER"))
        w, g = GEOM[cls]
        heads = []        # per end: [(head, net base)] -- in-side first
        try:
            for e in ends:
                kind = e[0]
                if kind == "slot":
                    heads.append([(slot_head(b, fps, e[1], e[2], cls), e[2])])
                elif kind == "ic":
                    kw = {}
                    if len(e) > 3:
                        kw["heading"] = e[3]
                    if len(e) > 4:
                        kw["out"] = e[4]
                    pp, pn = pads_on(e[1], e[2])
                    heads.append([(esc(pp, pn, "F.Cu", w, g, f"{e[1]}.{e[2]}", **kw), e[2])])
                elif kind == "drop":
                    heads.append([(drops[e[1:3]], e[2])])
                elif kind == "usblc6":
                    heads.append([(usblc6_head(b, fps, e[1], e[2], e[3], w, g), e[3])])
                elif kind == "caps":
                    _, rp, rn, nin, nout = e
                    side = []
                    for base in (nin, nout):
                        qp = next(p for p in fps[rp].Pads() if L.short(p.GetNetname()) == base + "_P")
                        qn = next(p for p in fps[rn].Pads() if L.short(p.GetNetname()) == base + "_N")
                        side.append((esc(qp, qn, "F.Cu", w, g, f"{rp}.{base}", out=0.05), base))
                    heads.append(side)
                else:                                        # thru
                    _, ref, base, (pi, ni), (po, no) = e
                    for a_, z_ in ((pi, po), (ni, no)):
                        qa, qz = pad(ref, a_), pad(ref, z_)
                        pairroute._track(b, qa.GetNet(), "F.Cu", pairgrid.pad_xy(qa), pairgrid.pad_xy(qz),
                                         w["F.Cu"], True)
                    heads.append([(esc(pad(ref, pi), pad(ref, ni), "F.Cu", w, g, f"{ref}.{pi}"), base),
                                  (esc(pad(ref, po), pad(ref, no), "F.Cu", w, g, f"{ref}.{po}"), base)])
            # the hops of a chain, shortest first: each deskews what fits on it and carries the rest; the
            # longest hop takes what is left, so the chain as a whole is matched
            hops = []
            for k in range(len(heads) - 1):
                (a, base), (z, _) = heads[k][-1], heads[k + 1][0]
                hops.append((math.dist(a.pt, z.pt), k, a, z, base))
            hops.sort(key=lambda h: h[0])
            carry = 0.0
            for i, (_dist, k, a, z, base) in enumerate(hops):
                last = i == len(hops) - 1
                plan = pr.route(base + "_P", base + "_N", a, z, w, g, name=f"{name}#{k}", extra=carry,
                                allow_left=not last or SKEW_TOL[cls] > 0)
                carry = plan["skew"]
                results.append((name, cls, plan))
            if abs(carry) > max(SKEW_TOL[cls], 0.05):
                raise ValueError(f"{carry:+.3f} mm of skew left, over the {SKEW_TOL[cls]} mm allowed for {cls}")
            if abs(carry) > 0.05:
                print(f"[{board}] {name}: {carry:+.3f} mm of skew left ({cls} allows {SKEW_TOL[cls]} mm)")
        except (pairgrid.RouteError, ValueError) as ex:
            failed.append(name)
            print(f"[{board}] PAIR FAILED: {name}: {ex}")
    for z in steer:
        b.Remove(z)
    return results, failed


def netclass_spec(b):
    """Pair classes at their outer-layer geometry (the rules file covers In3), power and ground."""
    allnets = [str(n) for n in b.GetNetsByName().keys() if str(n)]
    cls_of = {}
    for _name, cls, ends in chains():
        for e in ends:
            for base in e[2:] if e[0] in ("slot", "ic", "thru", "drop") else e[3:]:
                if isinstance(base, str):
                    cls_of[base] = cls
    spec = []
    for cls in ("HDMI", "USB3", "USB2"):
        members = [n for n in allnets if L.short(n)[-2:] in ("_P", "_N") and cls_of.get(L.short(n)[:-2]) == cls]
        wo, go = L.PAIR_OUTER[cls]
        spec.append((cls, members, wo, L.CLR, L.VIA, L.DRILL, (wo, go)))
    spec.append(("Power", [n for n in allnets if is_power(L.short(n))], POWER_W, 0.2, 0.6, 0.3, None))
    spec.append(("Supply", [n for n in allnets if is_supply(L.short(n))], SUPPLY_W, 0.2, 0.6, 0.3, None))
    spec.append(("Ground", [n for n in allnets if L.short(n) == "GND"], 0.3, L.CLR, L.VIA, L.DRILL, None))
    return [s for s in spec if s[1]]


# Supplies. Power: the 20 V input and chain feed (VBUS_PD ~2 A, VLINK 1.1 A to the chain), +5V (hub and four
# 0.5 A ports, ~2.5 A) and the bucks' switch nodes: 1.0 mm, outer layers only (1 oz: ~2.5 A at a 20 C rise, IPC-2152).
# Supply: the logic rails and the ports' switched VBUS (0.5 A each): 0.4 mm, any routing layer.
POWER = ("VBUS_PD", "VLINK", "+5V")
POWER_W, SUPPLY_W = 1.0, 0.4
SUPPLY = ("+3V3", "+1V2", "+3V3_HUB", "+1V1_HUB", "HUB_VBUS")


def is_power(name):
    return name in POWER or re.fullmatch(r"BUCK\d+_SW", name) is not None


def is_supply(name):
    return name in SUPPLY or re.fullmatch(r"DS\d_VBUS", name) is not None


PLANES = ("In1.Cu", "In2.Cu", "In4.Cu")          # solid GND (SPEC §9); In3 and the outer layers are poured GND
ROUTE_LAYERS = ("F.Cu", "In3.Cu", "B.Cu")


# In2 is a split plane: GND under every In3 pair (with In4 the striplines' two references, checked by
# pairreport.reference_gaps), supply islands where no pair runs on In3 (2026-12-02: with three solid GND planes the
# supplies had to be tracks, and Freerouting left ~150 supply connections open). Freerouting reaches an island
# through vias; what lies outside it is routed as tracks. Board-relative mm, polygons.
SPLIT_LAYER = "In2.Cu"
SPLIT_CLEARANCE = 0.3
SUPPLY_ISLANDS = [
    # the pair-free west (power, controller) and the strip north of the head-1 retimer
    ("+3V3", [(0, 0), (92, 0), (92, 15), (79, 15), (79, 27), (57, 27), (57, D), (0, D)]),
    # the retimers' cores (TMDS181 VCC 1.2 V): U210 west of the H2 lanes' In3 band, U110 west of the H1 lanes
    ("+1V2", [(57, 27), (69.5, 27), (69.5, 47.5), (57, 47.5)]),
    ("+1V2", [(79, 15), (91.5, 15), (91.5, 31), (79, 31)]),
    # the hub's four port switches, east of the slot-to-hub lanes
    ("+5V", [(125.5, 26), (W, 26), (W, 58), (125.5, 58)]),
]


def supply_islands(b):
    for name, poly in SUPPLY_ISLANDS:
        net = b.FindNet(name)
        if net is None:
            raise SystemExit(f"supply island: no net {name}")
        L.zone(b, net, SPLIT_LAYER, [P(x, y) for x, y in poly], priority=1, clearance=SPLIT_CLEARANCE)


# what the autorouter is told beyond the board itself (Freerouting here; tools/dsn_export.py for other routers)
CLASS_LAYERS = {"Power": ["F.Cu", "B.Cu"]}


def split_planes():
    return {SPLIT_LAYER: [[P(x, y) for x, y in poly] for _n, poly in SUPPLY_ISLANDS]}


def pre_route(board, out, log):
    """The board as the autorouter gets it: plane layers set, the supply islands on the split layer, GND pads to the
    planes (a locked stub and via each, so the router works around them), and every exposed pad checked for vias."""
    pcbgen.set_plane_layers(out, [x for x in PLANES if x != SPLIT_LAYER])
    b = pcbnew.LoadBoard(out)
    supply_islands(b)
    done, left = pcbgen.fanout_vias(b, "GND", via=L.VIA, drill=L.DRILL, track=0.25, clearance=0.2)
    if left:
        more, left = pcbgen.fanout_vias(b, "GND", pads=left, via=0.4, drill=0.2, track=0.2, clearance=0.15,
                                        max_dist=3.0)
        done += more
    pcbnew.SaveBoard(out, b)
    log(f"GND fan-out: {done} pads given a via to the planes, {len(left)} without room"
        + (f" ({', '.join(sorted({p.GetParentFootprint().GetReference() for p in left}))})" if left else ""))
    # every exposed pad reaches the planes through vias in it (its footprint's _ThermalVias or board vias)
    bare = [f"{ref}.{num} ({net})" for ref, num, net, n in pcbgen.exposed_pad_vias(b) if n == 0]
    if bare:
        raise SystemExit(f"[{board}] exposed pads without vias: {', '.join(bare)}")


def route_rest(board, out, minutes):
    """Everything that is not a pre-routed pair: pre_route, Freerouting for the signals and supplies on F.Cu / In3 /
    B.Cu, the solid GND planes, finish_route for what Freerouting left, then the GND pours on the routing layers and
    stitching vias."""
    import finish_route
    import freeroute

    def log(m):
        print(f"[{board}] {m}", flush=True)
    pre_route(board, out, log)
    ok = freeroute.run(out, drop_nets=("GND",), minutes=minutes, class_layers=CLASS_LAYERS,
                       split_planes=split_planes(), log=log)
    log(f"Freerouting: {'session imported' if ok else 'no session'}")
    b = pcbnew.LoadBoard(out)
    gnd = b.FindNet("GND")
    whole = L.rect(*P(0, 0), *P(W, D))
    for layer in PLANES:
        L.zone(b, gnd, layer, whole, priority=0, clearance=SPLIT_CLEARANCE if layer == SPLIT_LAYER else L.CLR)
    pcbnew.SaveBoard(out, b)
    pcbgen.refill(out)
    # the grid router's default on 6 layers keeps only In1 as a plane: give it this stack's routing and plane layers
    b = pcbnew.LoadBoard(out)
    kw = {"layers": [b.GetLayerID(x) for x in ROUTE_LAYERS], "plane_layers": tuple(b.GetLayerID(x) for x in PLANES)}
    left = finish_route.finish(out, log=log, max_rounds=40, router_kw=kw, stall_rounds=4)
    log(f"finish_route: {left} unconnected")
    b = pcbnew.LoadBoard(out)
    gnd = b.FindNet("GND")
    for layer in ROUTE_LAYERS:
        L.zone(b, gnd, layer, whole, priority=0)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    n_st = pcbgen.stitch_vias(b, "GND", pitch=2.0, via=L.VIA, drill=L.DRILL, clearance=0.2, spacing=1.0,
                              max_vias=4000)
    pcbnew.SaveBoard(out, b)
    pcbgen.unique_uuids(out)
    pcbgen.refill(out)
    log(f"GND pours on {', '.join(ROUTE_LAYERS)}, {n_st} stitching vias")


def pair_bases():
    """(net base, class) of every pair on the base, in chain order (a chain through AC caps has two bases)."""
    seen = {}
    for _name, cls, ends in chains():
        for e in ends:
            for base in e[2:] if e[0] in ("slot", "ic", "thru", "drop") else e[3:]:
                if isinstance(base, str):
                    seen.setdefault(base, cls)
    return list(seen.items())


# uncoupled length per pair (mm, as KiCad's diff_pair_uncoupled and pairreport measure it): fan-outs at pad pitch,
# flow-through parts, twists, and the deskew bumps. A bump (0.3 mm flat, ~0.29 mm high: under 2 x the gap, TI's
# limit for a matching bump) is ~1.1 mm of uncoupled copper for 0.12 mm of skew, so the pairs that cross a twist
# (13 of them: the link's pin order against the parts') carry 10-15 bumps. Measured on the routed board
# (2026-12-02): HDMI up to 17.3 (H2 lanes), USB 3 up to 10.9 (SS_RX), USB 2 up to 15.4 (DS3_D: the USB-A's D+ / D-
# pins are 2 mm apart and cross the USBLC6-2 on opposite sides of its body, ~8 mm of it). Each bump is a few ps
# long, at 5-6 Gb/s (167-200 ps per bit) and 480 Mb/s
UNCOUPLED_MAX = {"HDMI": 20.0, "USB3": 12.0, "USB2": 16.0}
# a pair that is one hop of a chain through AC caps (HUB_TX4 -> DS4_SSTX): the chain is matched as a whole (the
# router deskews each hop as far as it fits and carries the rest), so a hop may hold up to this much skew (mm,
# ~7 ps at 5 Gb/s: 3 % of a bit), cancelled within the chain a few mm away
HOP_SKEW_MAX = {"HDMI": 0.05, "USB3": 1.0, "USB2": 1.5}


def chain_bases():
    """{chain name: [net base of each hop, in order]}: a chain through AC caps changes net name at the caps."""
    out = {}
    for name, _cls, ends in chains():
        seq = []
        for e in ends:
            for base in (e[2:3] if e[0] in ("slot", "ic", "thru", "drop") else e[3:5] if e[0] == "caps" else
                         e[3:4]):
                if isinstance(base, str) and base not in seq:
                    seq.append(base)
        out[name] = seq
    return out


def _pairs(b):
    import pairreport
    full = {L.short(str(n)): str(n) for n in b.GetNetsByName().keys()}
    return [pairreport.Pair(base, full[base + "_P"], full[base + "_N"], cls) for base, cls in pair_bases()
            if base + "_P" in full and base + "_N" in full]


def skew_max(cls):
    return max(SKEW_TOL[cls], 0.05)


def write_rules(out):
    """The base's .kicad_dru (pairreport.dru_rules): per pair its class's gap window, spanning the outer and In3
    geometry, the uncoupled length allowed (fan-outs, twists, flow-through parts, bumps) and the P / N skew."""
    import drugen
    import pairreport
    window = {cls: (min(L.PAIR_OUTER[cls][1], L.PAIR_IN3[cls][1]) - 0.02, None,
                    max(L.PAIR_OUTER[cls][1], L.PAIR_IN3[cls][1]) + 0.02) for cls in GEOM}
    rules = pairreport.dru_rules(_pairs(pcbnew.LoadBoard(out)), window, UNCOUPLED_MAX,
                                 {cls: skew_max(cls) for cls in GEOM}, chains=chain_bases(),
                                 hop_skew_max=HOP_SKEW_MAX)
    drugen.write(out.replace(".kicad_pcb", ".kicad_dru"), rules)
    return len(rules)


def pair_report(board, out, results):
    """<project>-pairs.md (pairreport): per pair the lengths, skew, and per layer its length and coupled gap, checked
    against the stack's geometry (L.PAIR_OUTER / PAIR_IN3); per HDMI lane group the length spread. Returns the
    problems: a coupled gap off target, pair copper on a layer with no coupled run, a skew over the class's limit."""
    import pairreport
    b = pcbnew.LoadBoard(out)
    pairs = _pairs(b)
    rows = pairreport.measure(b, pairs)
    gap = {cls: {"F.Cu": L.PAIR_OUTER[cls][1], "B.Cu": L.PAIR_OUTER[cls][1], "In3.Cu": L.PAIR_IN3[cls][1]}
           for cls in GEOM}
    problems = pairreport.check(rows, gap=gap, skew_max={cls: skew_max(cls) for cls in GEOM},
                                uncoupled_max=UNCOUPLED_MAX, chains=chain_bases(), hop_skew_max=HOP_SKEW_MAX)
    # each pair over solid GND on the planes beside its layer (once the planes exist: after route_rest)
    if any(z.GetNetname() == "GND" and b.GetLayerName(z.GetLayer()) == "In1.Cu" for z in b.Zones()):
        for name, lay, rl, mm, at in pairreport.reference_gaps(b, pairs):
            problems.append(f"{name}: {mm:.1f} mm on {lay} without GND on {rl} (first at "
                            f"{at[0] - OX:.1f}, {at[1] - OY:.1f})")
    missing = {base for base, _ in pair_bases()} - {p.name for p in pairs}
    problems += [f"{m}: nets not on the board" for m in sorted(missing)]
    groups = {}
    for p in pairs:
        m = re.match(r"(H\d|MON\d)_", p.name)
        if m:
            groups.setdefault(m.group(1), []).append(p.name)
    twists = {}
    for name, _cls, plan in results:
        twists[name] = twists.get(name, 0) + len(plan["twists"])
    notes = ["Generated by layout.py from the routed board (tools/pairreport.py). Lengths are pad to pad as KiCad "
             "measures them (each via adds its run through the stack); skew is P minus N. HDMI and USB 3 pairs are "
             f"matched to 0.05 mm, USB 2 to {SKEW_TOL['USB2']} mm (~10 ps at 480 Mb/s). Gap: the edge spacing of the "
             "pair's coupled runs on that layer (targets: outer HDMI "
             f"{L.PAIR_OUTER['HDMI'][1]}, USB {L.PAIR_OUTER['USB3'][1]}; In3 HDMI {L.PAIR_IN3['HDMI'][1]}, USB "
             f"{L.PAIR_IN3['USB3'][1]} mm).", "",
             f"Twists (P and N swap sides at a layer change): {sum(twists.values())}: "
             + ", ".join(f"{k} {v}" for k, v in sorted(twists.items()) if v) + ".", "",
             "HDMI's lane-to-lane allowance is a fraction of a character time (tens of mm at 6 Gb/s) and the TMDS181 "
             "realigns its lanes, so the groups' length spread is reported, not matched.", "",
             "A USB 3 TX pair changes name at its AC caps (HUB_TXn -> DSn_SSTX): the chain is matched as a whole "
             f"(chain table below), and each hop may carry up to {HOP_SKEW_MAX['USB3']} mm. Runs farther apart than "
             "twice the target gap are escapes at pad pitch and count as uncoupled length (allowed per pair: HDMI "
             f"{UNCOUPLED_MAX['HDMI']}, USB 3 {UNCOUPLED_MAX['USB3']}, USB 2 {UNCOUPLED_MAX['USB2']} mm)."]
    path = pairreport.write_md(out.replace(".kicad_pcb", "-pairs.md"), f"{L.project_name(board)}: pair report",
                               rows, notes=notes, groups=groups, chains=chain_bases(), gap=gap)
    return path, problems


def build(board, kicad_dir, route=True):
    out = L.pcb_path(board, kicad_dir)
    bb, comps, nets_ = place(board, kicad_dir)
    results, failed = route_pairs(bb, board)
    twists = sum(len(p["twists"]) for _, _, p in results)
    done = {n for n, _, _ in results} - set(failed)
    print(f"[{board}] pairs: {len(done)} routed in {len(results)} hops ({twists} twists), {len(failed)} failed")
    L.write_project(out, netclass_spec(bb.board))
    bb.save(out, fill=False)
    pcbgen.apply_stackup(out, L.STACKUP)
    print(f"[{board}] placed {len(bb.footprints)} parts -> {out}")
    if route:
        route_rest(board, out, int(os.environ.get("KVM_ROUTE_MINUTES", "20")))
    n_rules = write_rules(out)
    rep, problems = pair_report(board, out, results)
    for p_ in problems:
        print(f"[{board}] PAIR: {p_}")
    print(f"[{board}] {n_rules} pair rules, report -> {rep}")
    if failed or problems:
        raise SystemExit(f"[{board}] {len(failed)} pairs not routed, {len(problems)} pair problems")
    return out
