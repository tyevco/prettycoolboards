"""Scripted differential-pair routing: both tracks of a pair from one centreline, as locked copper.

Freerouting knows nothing about pairs and the grid router routes P and N apart, so the high-speed pairs of a board
(HDMI TMDS lanes, USB 3 SuperSpeed, USB 2) are drawn here, from a centreline the layout script gives, before the
autorouters run around them (locked copper is never ripped or trimmed by pcbgen / finish_route).

    segs = [("F.Cu", [(10, 5), (30, 5), (35, 10)]), ("In3.Cu", [(35, 10), (60, 10)])]
    res = pairroute.route_pair(b, "H1_D0_P", "H1_D0_N", segs, width=0.12, gap=0.15, via=0.45, drill=0.25,
                               via_gap=0.3, gnd="GND", fence_pitch=1.5)

* The centreline runs between the two tracks. P is offset to the left of the direction of travel (KiCad's y axis
  points down, so the left normal of unit direction (dx, dy) is (dy, -dx)), N to the right.
* A change of layer from one segment list to the next is a via pair on the shared point. Around it the pair widens
  to the via pitch (`via` + `via_gap`) over `taper` mm on each side, and two return vias of `gnd` sit just outside
  the signal vias, so the return current changes reference plane next to the signal.
* `serpentine()` adds length to a centreline (both tracks get it) for matching pairs against each other. Its bumps
  turn left and right equally, so they add no skew inside the pair.
* After offsetting, the shorter track of the pair gets small outward bumps until P and N are within `skew_tol`
  (corners turn the inner track short).
* `width` and `gap` may be dicts keyed by layer name, for a pair whose geometry differs per layer (an outer-layer
  microstrip and an inner stripline of the same impedance). `extra` is P's length minus N's outside the segments
  (fan-out stubs drawn by the caller), so the deskew balances the whole pair.
* `fence_pitch` drops a row of `gnd` vias along each side of every straight run (stitching the reference planes
  around the pair). Nothing here checks clearance to other copper: KiCad's DRC does, with the pair rules from
  drugen.py.

All dimensions are mm.
"""

from __future__ import annotations

import math

try:
    import pcbnew
    MM = pcbnew.FromMM
except ImportError:            # the geometry is usable without KiCad (tests)
    pcbnew = None


# --------------------------------------------------------------------------- geometry
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _mul(a, k):
    return (a[0] * k, a[1] * k)


def _norm(a):
    return math.hypot(a[0], a[1])


def _unit(a):
    n = _norm(a)
    if n == 0:
        raise ValueError("zero-length segment in a centreline")
    return (a[0] / n, a[1] / n)


def per_layer(v, layer):
    """A width or gap given as one number or as {layer: value}."""
    return v[layer] if isinstance(v, dict) else v


def _left(d):
    """The normal 90 degrees counter-clockwise of unit direction d, as drawn (KiCad y points down)."""
    return (d[1], -d[0])


def length(pts):
    return sum(_norm(_sub(b, a)) for a, b in zip(pts, pts[1:]))


def _dedupe(pts, tol=1e-9):
    out = [pts[0]]
    for p in pts[1:]:
        if _norm(_sub(p, out[-1])) > tol:
            out.append(p)
    return out


def offset(pts, d):
    """Offset polyline `pts` by d (a number, or one per vertex) to the left of travel (negative: right), with
    mitred corners."""
    pts = _dedupe(pts)
    ds = list(d) if isinstance(d, (list, tuple)) else [d] * len(pts)
    if len(ds) != len(pts):
        raise ValueError("one offset per vertex")
    out = []
    for i, p in enumerate(pts):
        if i == 0:
            n = _left(_unit(_sub(pts[1], p)))
            out.append(_add(p, _mul(n, ds[i])))
        elif i == len(pts) - 1:
            n = _left(_unit(_sub(p, pts[i - 1])))
            out.append(_add(p, _mul(n, ds[i])))
        else:
            n1 = _left(_unit(_sub(p, pts[i - 1])))
            n2 = _left(_unit(_sub(pts[i + 1], p)))
            m = _add(n1, n2)
            if _norm(m) < 1e-9:
                raise ValueError(f"the centreline doubles back at {p}")
            m = _unit(m)
            cos = m[0] * n1[0] + m[1] * n1[1]
            if cos < 0.38:          # sharper than ~135 degrees of turn: the mitre would spike
                raise ValueError(f"a corner too sharp for a pair at {p}: use 45-degree corners")
            out.append(_add(p, _mul(m, ds[i] / cos)))
    return out


def _bump_pts(a, b, u0, w, amp, side, c):
    """Local chamfered bump on segment a->b starting u0 along it, width w, height amp to `side` (+1 left)."""
    d = _unit(_sub(b, a))
    n = _mul(_left(d), side)
    loc = [(0, 0), (c, c), (c, amp - c), (2 * c, amp), (w - 2 * c, amp), (w - c, amp - c), (w - c, c), (w, 0)]
    return [_add(_add(a, _mul(d, u0 + u)), _mul(n, v)) for u, v in loc]


def _longest(pts):
    k = max(range(len(pts) - 1), key=lambda i: _norm(_sub(pts[i + 1], pts[i])))
    return k, _norm(_sub(pts[k + 1], pts[k]))


def serpentine(pts, extra, amp_max, pitch, corner, margin=1.0):
    """Insert bumps on the longest segment of centreline `pts` so it gets `extra` mm longer. Bumps alternate sides,
    are `pitch` wide with `corner` chamfers, and stay `margin` mm clear of the segment's ends. Raises if the
    segment cannot hold them."""
    if extra <= 1e-6:
        return list(pts)
    k, seg = _longest(pts)
    a, b = pts[k], pts[k + 1]
    gain = lambda amp: length(_bump_pts(a, b, 0, pitch, amp, 1, corner)) - pitch  # noqa: E731
    if amp_max < 2 * corner or pitch < 4 * corner:
        raise ValueError("serpentine: amplitude must be >= 2 corners and pitch >= 4 corners")
    per = gain(amp_max)
    n = math.ceil(extra / per)
    room = seg - 2 * margin
    if n * pitch + (n - 1) * pitch > room:
        raise ValueError(f"serpentine: {n} bumps of {pitch} mm do not fit in a {seg:.2f} mm segment")
    want = extra / n
    lo, hi = 2 * corner, amp_max          # bisection: gain() rises with amp
    if gain(lo) > want:
        lo = hi = 2 * corner              # the smallest bump already overshoots: accept it (reported by length)
    for _ in range(60):
        mid = (lo + hi) / 2
        if gain(mid) < want:
            lo = mid
        else:
            hi = mid
    amp = (lo + hi) / 2
    start = (seg - (2 * n - 1) * pitch) / 2
    body = []
    for i in range(n):
        body += _bump_pts(a, b, start + 2 * i * pitch, pitch, amp, 1 if i % 2 == 0 else -1, corner)
    return pts[:k + 1] + body + pts[k + 1:]


def _deskew(line, other_side, skew, h_max, flat, end_margin=0.0):
    """Bumps on `line` (away from its partner, which is on `other_side`) adding `skew` mm: 45-degree trapezoids of
    height `h_max`, as many as fit on the longest segment, then the next longest, and so on; the last bump is
    lowered to land the skew exactly. No bump comes within `end_margin` (along the line) of either end, where the
    line meets pads. Returns (line, skew left over that did not fit)."""
    if skew <= 1e-6:
        return line, 0.0
    per_h = 2 * math.sqrt(2) - 2                       # length added per mm of bump height
    w = 2 * h_max + flat
    total = length(line)
    at = [0.0]
    for k in range(len(line) - 1):
        at.append(at[-1] + _norm(_sub(line[k + 1], line[k])))

    def usable(k):
        seg = at[k + 1] - at[k]
        lo = max(0.0, end_margin - at[k])
        hi = min(seg, total - end_margin - at[k])
        return lo, hi
    segs = sorted(range(len(line) - 1), key=lambda k: -(usable(k)[1] - usable(k)[0]))
    plan = {}                                          # segment index -> bump heights
    left = skew
    for k in segs:
        if left <= 1e-6:
            break
        lo, hi = usable(k)
        seg = hi - lo
        fit = int((seg + w) // (2 * w)) if seg >= 2 * w else 0
        hs = []
        while fit and left > 1e-6:
            h = min(h_max, left / per_h)
            hs.append(h)
            left -= per_h * h
            fit -= 1
        if hs:
            plan[k] = hs
    out = [line[0]]
    for k in range(len(line) - 1):
        a, b = line[k], line[k + 1]
        if k in plan:
            seg = _norm(_sub(b, a))
            d = _unit(_sub(b, a))
            n = _mul(_left(d), -other_side)
            hs = plan[k]
            span = (2 * len(hs) - 1) * w
            lo, hi = usable(k)
            start = lo + (hi - lo - span) / 2
            for i, h in enumerate(hs):
                u0 = start + 2 * i * w + (h_max - h)        # a lower bump keeps its 45-degree flanks, centred
                for u, v in ((0, 0), (h, h), (h + flat, h), (2 * h + flat, 0)):
                    out.append(_add(_add(a, _mul(d, u0 + u)), _mul(n, v)))
        out.append(b)
    return out, max(left, 0.0)


# --------------------------------------------------------------------------- planning (no KiCad needed)
def plan_pair(segments, width, gap, via=0.45, via_gap=0.3, taper=0.5, skew_tol=0.02, deskew_h=None,
              deskew_flat=0.3, extra=0.0, allow_left=False, end_margin=0.0):
    """The pair's geometry from `segments` [(layer, [(x, y), ...]), ...]: returns a dict with 'p' and 'n', each a
    list of (layer, points), 'vias' [(p_xy, n_xy, centre, normal)], and the lengths and skew (P minus N, `extra`
    included). The deskew bumps go on the shorter line's longest segments, over as many layer pieces as needed; with
    `allow_left` a skew that does not fit is left in 'skew' instead of raising."""
    if not segments:
        raise ValueError("no segments")
    for (_, a), (_, b) in zip(segments, segments[1:]):
        if _norm(_sub(a[-1], b[0])) > 1e-6:
            raise ValueError(f"a layer change must share its point: {a[-1]} vs {b[0]}")
    dv = (via + via_gap) / 2
    p_out, n_out, vias = [], [], []
    for si, (layer, pts) in enumerate(segments):
        d = (per_layer(width, layer) + per_layer(gap, layer)) / 2
        pts = _dedupe(list(pts))
        if len(pts) < 2:
            raise ValueError(f"segment {si} on {layer} needs two points")
        ds = [d] * len(pts)
        # widen to the via pitch at a layer change, back to the pair pitch `taper` along the run
        if si > 0:
            ds[0] = dv
            u = _unit(_sub(pts[1], pts[0]))
            if _norm(_sub(pts[1], pts[0])) > taper + 1e-6:
                pts.insert(1, _add(pts[0], _mul(u, taper)))
                ds.insert(1, d)
        if si < len(segments) - 1:
            ds[-1] = dv
            u = _unit(_sub(pts[-1], pts[-2]))
            if _norm(_sub(pts[-1], pts[-2])) > taper + 1e-6:
                pts.insert(len(pts) - 1, _add(pts[-1], _mul(u, -taper)))
                ds.insert(len(ds) - 1, d)
        p_out.append((layer, offset(pts, ds)))
        n_out.append((layer, offset(pts, [-x for x in ds])))
        if si < len(segments) - 1:
            u = _unit(_sub(pts[-1], pts[-2]))
            vias.append((p_out[-1][1][-1], n_out[-1][1][-1], pts[-1], _left(u)))
    lp = sum(length(x) for _, x in p_out)
    ln = sum(length(x) for _, x in n_out)
    skew = lp + extra - ln
    if abs(skew) > skew_tol:
        short, side = (n_out, -1) if skew > 0 else (p_out, +1)
        left = abs(skew)
        for k in sorted(range(len(short)), key=lambda i: -_longest(short[i][1])[1]):
            if left <= skew_tol:
                break
            h = deskew_h if deskew_h is not None else per_layer(gap, short[k][0]) * 2
            line, left = _deskew(short[k][1], -side, left, h, deskew_flat,
                                 end_margin if k in (0, len(short) - 1) else 0.0)
            short[k] = (short[k][0], line)
        if left > max(skew_tol, 1e-3) and not allow_left:
            raise ValueError(f"deskew: {abs(skew):.3f} mm does not fit on the pair ({left:.3f} mm left over)")
        lp = sum(length(x) for _, x in p_out)
        ln = sum(length(x) for _, x in n_out)
    return {"p": p_out, "n": n_out, "vias": vias, "len_p": lp, "len_n": ln, "skew": lp + extra - ln,
            "len": (lp + ln) / 2}


def fence_points(segments, pair_half, via, clear, pitch, end_skip=1.0):
    """GND fence via centres along both sides of every straight run of the centreline."""
    out = []
    off = pair_half + via / 2 + clear
    for _, pts in segments:
        for a, b in zip(pts, pts[1:]):
            seg = _norm(_sub(b, a))
            if seg < 2 * end_skip + pitch:
                continue
            u = _unit(_sub(b, a))
            n = _left(u)
            k = int((seg - 2 * end_skip) // pitch)
            s0 = (seg - k * pitch) / 2
            for i in range(k + 1):
                c = _add(a, _mul(u, s0 + i * pitch))
                out += [_add(c, _mul(n, off)), _add(c, _mul(n, -off))]
    return out


# --------------------------------------------------------------------------- KiCad
def _net(b, name):
    ni = b.GetNetInfo().GetNetItem(name)
    if ni is None:
        ni = pcbnew.NETINFO_ITEM(b, name)
        b.Add(ni)
    return ni


def _track(b, net, layer, p, q, w, locked):
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(MM(p[0]), MM(p[1])))
    t.SetEnd(pcbnew.VECTOR2I(MM(q[0]), MM(q[1])))
    t.SetWidth(MM(w))
    t.SetLayer(b.GetLayerID(layer))
    t.SetNet(net)
    t.SetLocked(locked)
    b.Add(t)
    return t


def _via(b, net, p, dia, drill, locked):
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(pcbnew.VECTOR2I(MM(p[0]), MM(p[1])))
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetWidth(MM(dia))
    v.SetDrill(MM(drill))
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetNet(net)
    v.SetLocked(locked)
    b.Add(v)
    return v


def route_pair(b, p_net, n_net, segments, width, gap, via=0.45, drill=0.25, via_gap=0.3, taper=0.5,
               gnd=None, return_clear=0.2, fence_pitch=None, fence_clear=0.25, skew_tol=0.02, locked=True,
               extra=0.0, deskew_h=None):
    """Draw the pair on board `b` (see the module docstring). Returns plan_pair()'s dict plus 'fence' (via
    centres) and 'items' (the created tracks and vias)."""
    plan = plan_pair(segments, width, gap, via, via_gap, taper, skew_tol, deskew_h=deskew_h, extra=extra)
    return draw_plan(b, p_net, n_net, plan, segments, width, gap, via, drill, via_gap, taper, gnd, return_clear,
                     fence_pitch, fence_clear, locked)


def draw_plan(b, p_net, n_net, plan, segments, width, gap, via=0.45, drill=0.25, via_gap=0.3, taper=0.5,
              gnd=None, return_clear=0.2, fence_pitch=None, fence_clear=0.25, locked=True):
    """Draw a plan_pair() result (tracks, vias, return vias, optional fence) and return it with 'items'."""
    pn, nn = _net(b, p_net), _net(b, n_net)
    items = []
    for net, lines in ((pn, plan["p"]), (nn, plan["n"])):
        for layer, pts in lines:
            for p, q in zip(pts, pts[1:]):
                items.append(_track(b, net, layer, p, q, per_layer(width, layer), locked))
    g = _net(b, gnd) if gnd else None
    for p_xy, n_xy, c, nrm in plan["vias"]:
        items.append(_via(b, pn, p_xy, via, drill, locked))
        items.append(_via(b, nn, n_xy, via, drill, locked))
        if g is not None:
            r = (via + via_gap) / 2 + via + return_clear
            items.append(_via(b, g, _add(c, _mul(nrm, r)), via, drill, locked))
            items.append(_via(b, g, _add(c, _mul(nrm, -r)), via, drill, locked))
    fence = []
    if g is not None and fence_pitch:
        wmax = max(per_layer(width, lay) for lay, _ in segments)
        gmax = max(per_layer(gap, lay) for lay, _ in segments)
        fence = fence_points(segments, (wmax + gmax) / 2 + wmax / 2, via, fence_clear, fence_pitch,
                             end_skip=taper + via)
        for f in fence:
            items.append(_via(b, g, f, via, drill, locked))
    plan["fence"] = fence
    plan["items"] = items
    return plan


def net_length(b, name):
    """Routed track length of net `name` on board `b`, mm (vias not counted)."""
    total = 0.0
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == name:
            total += pcbnew.ToMM(t.GetLength())
    return total
