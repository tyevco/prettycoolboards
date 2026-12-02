"""Grid router for differential pairs: finds each pair's centreline around everything already on the board, then
draws both tracks with pairroute.route_pair (locked, so the autorouters route the rest around them).

    pr = pairgrid.PairRouter(b, layers=("F.Cu", "In3.Cu"))
    a = pairgrid.escape(b, pad("U110", "35"), pad("U110", "34"), "F.Cu", 0.13, 0.18)
    z = pairgrid.escape(b, pad("J101", "1"), pad("J101", "3"), "F.Cu", 0.13, 0.18)
    plan = pr.route("MON1_D2_P", "MON1_D2_N", a, z, width={"F.Cu": 0.13, "In3.Cu": 0.125},
                    gap={"F.Cu": 0.18, "In3.Cu": 0.325})

* **Heads.** Each end of a pair is a `Head`: a point on the pair's centreline, the layer, the heading (one of eight
  45-degree directions, pointing away from the part) and which side P is on. `escape()` draws the two fan-out stubs
  from a P pad and an N pad to a head (straight out of the pads, a 45-degree neck to the pair pitch). A part whose
  pads need more than that (a staggered through-hole slot) gets a head from the layout script.
* **Polarity.** Going from head A to head B, P is left of the travel direction, so P is left of A's heading and
  right of B's. Rotating a part never changes which side its P is on, so two parts can disagree whatever the
  placement (the KVM base's link slot and its retimers' inputs do). Then the path takes one **twist**: a layer
  change on which P and N cross over each other (`twist_block()`, two vias like any layer change, plus GND return
  vias). `allow_twist=False` makes a disagreement an error instead.
* **Search.** Obstacles are every other net's pads, tracks and vias, holes, rule areas and the board edge,
  rasterised on a `grid` (mm) and grown by the pair's half width plus `clearance`. Zones are not obstacles (they
  are refilled around the pair). The state is (layer, cell, direction, straight run), so the centreline only
  turns 45 degrees at a time and runs at least `min_run` mm between turns and around a via. A layer change is a
  via pair with two GND return vias; it needs a clear disc (`via_env()`) on every copper layer.
* **Drawing.** The cell path becomes a polyline (one vertex per turn, its ends moved onto the heads exactly), and
  route_pair offsets it into P and N and deskews the pair, the stubs' difference (`Head.extra`) included.

Nothing here checks the result: KiCad's DRC does, with the pair rules from drugen.py.
"""

from __future__ import annotations

import heapq
import math
import os
import re
from dataclasses import dataclass

import numpy as np
import pcbnew
from scipy import ndimage

import pairroute
from finish_route import Grid, _item_polys, _poly_arrays

MM = pcbnew.FromMM
TO = pcbnew.ToMM
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]    # (dx, dy); y points down
SQ2 = math.sqrt(2.0)


class RouteError(RuntimeError):
    pass


@dataclass
class Head:
    layer: str
    pt: tuple
    heading: int            # index into DIRS, away from the part
    p_left: bool            # P is on the left of `heading` (KiCad y points down: left of (dx, dy) is (dy, -dx))
    extra: float = 0.0      # P's stub length minus N's
    name: str = ""


def unit(k):
    dx, dy = DIRS[k]
    n = math.hypot(dx, dy)
    return dx / n, dy / n


def dir_index(v):
    """The DIRS index nearest to direction v."""
    a = math.atan2(v[1], v[0])
    return int(round(a / (math.pi / 4))) % 8


def pad_xy(pad):
    p = pad.GetPosition()
    return TO(p.x), TO(p.y)


def _extent(pad, h):
    """Half the pad's extent along unit direction h (mm)."""
    ps = pcbnew.SHAPE_POLY_SET()
    lay = pcbnew.F_Cu if pad.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
    pad.TransformShapeToPolygon(ps, lay, 0, MM(0.005), pcbnew.ERROR_OUTSIDE)
    c = pad_xy(pad)
    best = 0.0
    for i in range(ps.OutlineCount()):
        ch = ps.Outline(i)
        for j in range(ch.PointCount()):
            q = ch.CPoint(j)
            best = max(best, (TO(q.x) - c[0]) * h[0] + (TO(q.y) - c[1]) * h[1])
    return best


def escape(b, p_pad, n_pad, layer, width, gap, heading=None, out=None, name="", locked=True):
    """Draw the fan-out stubs from two pads to a pair head and return the Head.

    The heading defaults to the normal of the P-N line pointing away from the footprint's centre. Each stub runs
    straight out along the heading until both have cleared their pads by `out` (default 0.1 mm past the pad), then
    necks in at 45 degrees to the pair pitch on `layer`."""
    pp, pn = pad_xy(p_pad), pad_xy(n_pad)
    mid = ((pp[0] + pn[0]) / 2, (pp[1] + pn[1]) / 2)
    if heading is None:
        v = (pn[0] - pp[0], pn[1] - pp[1])
        perp = (-v[1], v[0])
        fpc = p_pad.GetParentFootprint().GetPosition()
        if perp[0] * (mid[0] - TO(fpc.x)) + perp[1] * (mid[1] - TO(fpc.y)) < 0:
            perp = (-perp[0], -perp[1])
        heading = dir_index(perp)
    h = unit(heading)
    left = (h[1], -h[0])
    along = lambda q: (q[0] - mid[0]) * h[0] + (q[1] - mid[1]) * h[1]       # noqa: E731
    lat = lambda q: (q[0] - mid[0]) * left[0] + (q[1] - mid[1]) * left[1]   # noqa: E731
    p_left = lat(pp) > lat(pn)
    d = (width + gap) / 2
    tp, tn = (d, -d) if p_left else (-d, d)
    if out is None:
        out = 0.1
    s0 = max(along(pp) + _extent(p_pad, h), along(pn) + _extent(n_pad, h)) + out
    dp, dn = abs(lat(pp) - tp), abs(lat(pn) - tn)
    s1 = s0 + max(dp, dn)
    to_xy = lambda s, t: (mid[0] + h[0] * s + left[0] * t, mid[1] + h[1] * s + left[1] * t)  # noqa: E731
    lens = []
    net_items = []
    for pad, q, t, dd in ((p_pad, pp, tp, dp), (n_pad, pn, tn, dn)):
        pts = [q, to_xy(s0, lat(q))]
        if dd > 1e-4:
            pts.append(to_xy(s0 + dd, t))
        pts.append(to_xy(s1, t))
        pts = pairroute._dedupe(pts, 1e-4)
        net = pad.GetNet()
        for u, v in zip(pts, pts[1:]):
            net_items.append(pairroute._track(b, net, layer, u, v, width, locked))
        lens.append(pairroute.length(pts))
    return Head(layer, to_xy(s1, 0.0), heading, p_left, lens[0] - lens[1], name)


class PairRouter:
    def __init__(self, b, layers=("F.Cu", "In3.Cu"), grid=0.1, clearance=0.2, via=0.45, drill=0.25, via_gap=0.3,
                 return_clear=0.2, gnd="GND", via_cost=12.0, turn_cost=1.0, min_run=0.5, margin=8.0,
                 hole_clearance=0.25, edge_clearance=0.5, max_expand=4_000_000, allow_twist=True, bump=0.3, bump_margin=3.0, greed=1.0, log=print):
        self.b = b
        self.layers = list(layers)
        self.g = grid
        self.clr = clearance
        self.via, self.drill, self.via_gap = via, drill, via_gap
        self.return_clear = return_clear
        self.gnd = gnd
        self.via_cost = via_cost / grid          # mm -> cells
        self.turn_cost = turn_cost / grid
        self.R = max(1, int(math.ceil(min_run / grid)))
        self.margin = margin
        self.hole_clr = hole_clearance
        self.edge_clr = edge_clearance
        self.max_expand = max_expand
        self.bump_margin = bump_margin    # no deskew bump this close to a route's ends (the pads' fan-out)
        self.greed = greed        # heuristic weight: > 1 searches far fewer cells for a path at most that much longer
        self.allow_twist = allow_twist
        self.bump = bump          # deskew bump height: kept free beside every pair, so bumps never touch
        self.log = log
        self.cu = [b.GetLayerID(n) for n in self.copper_names()]
        bb = b.GetBoardEdgesBoundingBox()
        self.board_box = (TO(bb.GetLeft()), TO(bb.GetTop()), TO(bb.GetRight()), TO(bb.GetBottom()))
        self.outline = pcbnew.SHAPE_POLY_SET()
        b.GetBoardPolygonOutlines(self.outline, True)
        self.routed = []

    def copper_names(self):
        n = self.b.GetCopperLayerCount()
        return ["F.Cu"] + [f"In{i}.Cu" for i in range(1, n - 1)] + ["B.Cu"]

    def via_env(self):
        """Radius (mm) of the disc a layer change needs clear on every copper layer: the GND return vias' outer
        edge plus the clearance."""
        r = (self.via + self.via_gap) / 2 + self.via + self.return_clear
        return r + self.via / 2 + max(self.clr, self.hole_clr)

    # ------------------------------------------------------------------ obstacles
    def _occupancy(self, grid, skip_nets):
        """Raw copper per copper layer (dict layer id -> bool mask), every net but `skip_nets`, slightly grown so
        thin items are not missed between cell centres; plus a hole mask (all layers). Rule areas that forbid tracks
        are copper; those that forbid only vias go to self._novia (no via there, tracks may pass)."""
        x0, y0 = grid.x0, grid.y0
        x1, y1 = x0 + grid.nx * grid.g, y0 + grid.ny * grid.g
        grow = grid.g * 0.75
        occ = {lid: np.zeros((grid.ny, grid.nx), bool) for lid in self.cu}
        holes = np.zeros((grid.ny, grid.nx), bool)
        self._novia = np.zeros((grid.ny, grid.nx), bool)

        def near(item, pad=2.0):
            bb = item.GetBoundingBox()
            return not (TO(bb.GetRight()) < x0 - pad or TO(bb.GetLeft()) > x1 + pad or
                        TO(bb.GetBottom()) < y0 - pad or TO(bb.GetTop()) > y1 + pad)

        for fp in self.b.GetFootprints():
            if not near(fp, 3.0):
                continue
            for pad in fp.Pads():
                if not near(pad):
                    continue
                if pad.GetDrillSizeX() > 0:
                    c = pad_xy(pad)
                    grid.mark_circle(holes, c[0], c[1], TO(pad.GetDrillSizeX()) / 2 + grow)
                if pad.GetNetname() in skip_nets:
                    continue
                for lid in self.cu:       # FlashLayer: a through-hole pad with its unused inner pads removed
                    if pad.IsOnLayer(lid) and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH and pad.FlashLayer(lid):
                        grid.mark_polys(occ[lid], _item_polys(pad, lid), grow)
        for t in self.b.GetTracks():
            if t.GetNetname() in skip_nets or not near(t):
                continue
            if t.Type() == pcbnew.PCB_VIA_T:
                c = (TO(t.GetPosition().x), TO(t.GetPosition().y))
                for lid in self.cu:
                    grid.mark_circle(occ[lid], c[0], c[1], TO(t.GetWidth(pcbnew.F_Cu)) / 2 + grow)
                grid.mark_circle(holes, c[0], c[1], TO(t.GetDrillValue()) / 2 + grow)
            elif t.GetLayer() in occ:
                grid.mark_polys(occ[t.GetLayer()], _item_polys(t, t.GetLayer()), grow)
        for z in self.b.Zones():
            if not z.GetIsRuleArea() or not near(z):
                continue
            poly = _poly_arrays(pcbnew.SHAPE_POLY_SET(z.Outline()))
            if not z.GetDoNotAllowTracks():
                if z.GetDoNotAllowVias():
                    grid.mark_polys(self._novia, poly, 0.0)
                continue
            for lid in self.cu:
                if z.IsOnLayer(lid):
                    grid.mark_polys(occ[lid], poly, 0.0)
        for d in self.b.GetDrawings():          # free graphic copper (logos, test patterns)
            if d.GetLayer() in occ and near(d):
                grid.mark_polys(occ[d.GetLayer()], _item_polys(d, d.GetLayer()), grow)
        return occ, holes

    def _edge_dist(self, grid):
        """Distance (mm) from each cell to the board edge; negative-free: cells outside the board get 0."""
        inside = np.zeros((grid.ny, grid.nx), bool)
        grid.mark_polys(inside, _poly_arrays(self.outline), 0.0)
        return ndimage.distance_transform_edt(inside) * grid.g

    # ------------------------------------------------------------------ search
    def route(self, p_net, n_net, a, z, width, gap, name=None, locked=True, extra=0.0, allow_left=False):
        """Route pair P/N from head `a` to head `z` (either order) and draw it. If the heads disagree on polarity
        (P left of both headings, or right of both), the path takes one twist: a layer change on which P and N
        cross (`twist_block()`). `extra` is P minus N carried in from the rest of a chain (deskewed here too); with
        `allow_left` a skew that does not fit is returned in 'skew' (to carry on) instead of raising. Returns a dict
        with the lengths, the skew and 'parts' (the centreline pieces)."""
        name = name or p_net
        need = 1 if a.p_left == z.p_left else 0
        if need and not self.allow_twist:
            raise RouteError(f"{name}: P is on the {'left' if a.p_left else 'right'} of both heads' headings "
                             f"({a.name or a.pt} and {z.name or z.pt}); the pair would have to cross over")
        if not need and not a.p_left:
            a, z = z, a
        g = self.g
        bx0, by0, bx1, by1 = self.board_box
        x0 = max(bx0, min(a.pt[0], z.pt[0]) - self.margin)
        y0 = max(by0, min(a.pt[1], z.pt[1]) - self.margin)
        x1 = min(bx1, max(a.pt[0], z.pt[0]) + self.margin)
        y1 = min(by1, max(a.pt[1], z.pt[1]) + self.margin)
        # put head a exactly on a cell
        x0 = a.pt[0] - math.ceil((a.pt[0] - x0) / g) * g
        y0 = a.pt[1] - math.ceil((a.pt[1] - y0) / g) * g
        grid = Grid(x0, y0, x1, y1, g)
        pn, nn = self._full(p_net), self._full(n_net)
        self.b.BuildConnectivity()          # FlashLayer() needs it
        occ, holes = self._occupancy(grid, {pn, nn})
        edge = self._edge_dist(grid)
        hd = ndimage.distance_transform_edt(~holes) * g
        # room for this pair's deskew bumps is kept free along its way, but not near its ends, where no bump goes
        # (bump_margin): there the pair fans out of pins at their own pitch, beside its neighbours
        yy, xx = np.mgrid[0:grid.ny, 0:grid.nx]
        px, py = grid.x0 + xx * g, grid.y0 + yy * g
        near_end = np.zeros((grid.ny, grid.nx), bool)
        for h in (a, z):
            near_end |= np.hypot(px - h.pt[0], py - h.pt[1]) < self.bump_margin
        free = []
        for lay in self.layers:
            lid = self.b.GetLayerID(lay)
            hw = pairroute.per_layer(width, lay) + pairroute.per_layer(gap, lay) / 2
            hw = np.where(near_end, hw, hw + self.bump)
            dist = ndimage.distance_transform_edt(~occ[lid]) * g
            free.append((dist >= hw + self.clr + 0.5 * g) & (hd >= hw + self.hole_clr + 0.5 * g) &
                        (edge >= hw + self.edge_clr))
        env = self.via_env()
        vfree = (edge >= env) & (hd >= env)
        for lid in self.cu:
            vfree &= ndimage.distance_transform_edt(~occ[lid]) * g >= env
        vfree &= ~self._novia
        ka, kz = self.layers.index(a.layer), self.layers.index(z.layer)
        sa, sz = grid.idx(*a.pt), grid.idx(*z.pt)
        da, dz = a.heading, (z.heading + 4) % 8
        # the heads' own lead-in: a short corridor along the heading is taken as free (the stubs' area)
        for k, (ix, iy), dk in ((ka, sa, da), (kz, sz, z.heading)):
            dx, dy = DIRS[dk]
            for s in range(0, self.R + 2):
                xx, yy = ix + dx * s, iy + dy * s
                if 0 <= xx < grid.nx and 0 <= yy < grid.ny:
                    free[k][yy, xx] = True
        self._why = "no way through"
        path = self._astar(grid, free, vfree, (ka, sa[1], sa[0], da), (kz, sz[1], sz[0], dz, need))
        if path is None:
            if os.environ.get("PAIRGRID_DUMP"):
                self._dump(os.environ["PAIRGRID_DUMP"], name, grid, free, vfree, a, z)
            raise RouteError(f"{name}: no path from {a.name or a.pt} to {z.name or z.pt} ({self._why})")
        parts, twists = self._polyline(grid, path, a, z)
        return self._draw(pn, nn, parts, twists, a, z, width, gap, name, locked, extra, allow_left)

    def _dump(self, out_dir, name, grid, free, vfree, a, z):
        """Debug picture of a failed search (PAIRGRID_DUMP=dir): per layer, where the pair's centreline may go
        (white), where a via may also go (light blue), and the two heads (green = a, red = z)."""
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        os.makedirs(out_dir, exist_ok=True)
        fig, axes = plt.subplots(1, len(free), figsize=(7 * len(free), 7))
        ext = (grid.x0, grid.x0 + grid.nx * grid.g, grid.y0 + grid.ny * grid.g, grid.y0)
        for ax, lay, f in zip(np.atleast_1d(axes), self.layers, free):
            img = np.zeros(f.shape + (3,))
            img[f] = (1, 1, 1)
            img[f & vfree] = (0.75, 0.88, 1)
            ax.imshow(img, extent=ext, interpolation="nearest")
            for h, c in ((a, "g"), (z, "r")):
                ax.plot(*h.pt, "o", color=c)
                dx, dy = DIRS[h.heading]
                ax.arrow(h.pt[0], h.pt[1], dx, dy, color=c, width=0.05)
            ax.set_title(f"{name} {lay}")
        fig.savefig(os.path.join(out_dir, f"{re.sub(r'[^A-Za-z0-9_]', '_', name)}.png"), dpi=110)
        plt.close(fig)

    def _draw(self, pn, nn, parts, twists, a, z, width, gap, name, locked, extra=0.0, allow_left=False):
        """Draw the centreline pieces (P/N roles swapped after each twist) and the twist blocks between them. The
        whole pair's skew (heads, pieces, twists) is planned first and deskewed on the pieces with the longest
        straight runs, as many as it takes."""
        sides = [a.p_left if i % 2 == 0 else not a.p_left for i in range(len(parts))]
        # P minus N of each piece as planned without deskew, and of each twist
        def pn_of(plan, p_left):
            return (plan["len_p"] - plan["len_n"]) if p_left else (plan["len_n"] - plan["len_p"])

        def plan_of(segs, extra=0.0, tol=1e9):
            return pairroute.plan_pair(segs, width, gap, self.via, self.via_gap, 0.5, tol, extra=extra, deskew_h=self.bump, end_margin=self.bump_margin,
                                       allow_left=True)
        plans = [plan_of(s) for s in parts]
        tw = [self._twist_geom(t, width, gap) for t in twists]
        tw_pn = [(g_["len_left"] - g_["len_right"]) if sides[i] else (g_["len_right"] - g_["len_left"])
                 for i, g_ in enumerate(tw)]
        contrib = [pn_of(p, s) for p, s in zip(plans, sides)]
        fixed = a.extra + z.extra + extra + sum(tw_pn)
        order = sorted(range(len(parts)), key=lambda i: -max(pairroute._longest(pts)[1] for _, pts in parts[i]))
        for i in order:
            rest = fixed + sum(c for k, c in enumerate(contrib) if k != i)
            if abs(rest + contrib[i]) <= 0.02:
                break
            plans[i] = plan_of(parts[i], extra=rest if sides[i] else -rest, tol=0.02)
            contrib[i] = pn_of(plans[i], sides[i])
        skew = fixed + sum(contrib)
        if abs(skew) > 0.05 and not allow_left:
            raise RouteError(f"{name}: {skew:+.3f} mm of skew does not fit on the pair's straight runs")
        items = []
        len_p = len_n = 0.0
        for i, segs in enumerate(parts):
            left, right = (pn, nn) if sides[i] else (nn, pn)
            plan = pairroute.draw_plan(self.b, left, right, plans[i], segs, width, gap, self.via, self.drill,
                                       self.via_gap, 0.5, self.gnd, self.return_clear, locked=locked)
            items += plan["items"]
            lp, ln = (plan["len_p"], plan["len_n"]) if sides[i] else (plan["len_n"], plan["len_p"])
            len_p += lp
            len_n += ln
            if i < len(twists):
                blk = self.twist_block(left, right, twists[i], width, gap, locked)
                items += blk["items"]
                bp, bn = (blk["len_left"], blk["len_right"]) if sides[i] else (blk["len_right"], blk["len_left"])
                len_p += bp
                len_n += bn
        out = {"name": name, "parts": parts, "twists": twists, "len_p": len_p, "len_n": len_n,
               "skew": len_p + a.extra + z.extra + extra - len_n, "items": items}
        out["len"] = (len_p + len_n) / 2
        self.routed.append(out)
        return out

    def twist_block(self, left_net, right_net, t, width, gap, locked=True):
        """The crossover at a twist: the pair arrives on layer t['l1'] at t['p0'] travelling t['dir'] with
        `left_net` on the left, and leaves on t['l2'] at t['p1'] with it on the right. The right track drops first
        (via on its own side), then the left track crosses over on l1 to a via behind it; on l2 the first track
        crosses back the other way. Two GND return vias sit beside the crossing."""
        g_ = self._twist_geom(t, width, gap)
        l1, l2 = t["l1"], t["l2"]
        left_l1, left_l2, right_l1, right_l2 = g_["left_l1"], g_["left_l2"], g_["right_l1"], g_["right_l2"]
        b = self.b
        ln_, rn_ = pairroute._net(b, left_net), pairroute._net(b, right_net)
        items = []
        for net, lay, pts in ((ln_, l1, left_l1), (ln_, l2, left_l2), (rn_, l1, right_l1), (rn_, l2, right_l2)):
            w = pairroute.per_layer(width, lay)
            for p, q in zip(pts, pts[1:]):
                items.append(pairroute._track(b, net, lay, p, q, w, locked))
        items.append(pairroute._via(b, ln_, g_["via_left"], self.via, self.drill, locked))
        items.append(pairroute._via(b, rn_, g_["via_right"], self.via, self.drill, locked))
        g = pairroute._net(b, self.gnd)
        for q in g_["returns"]:
            items.append(pairroute._via(b, g, q, self.via, self.drill, locked))
        return {"items": items, "len_left": g_["len_left"], "len_right": g_["len_right"]}

    def _twist_geom(self, t, width, gap):
        """The twist block's tracks, vias and lengths (twist_block() draws them)."""
        u = unit(t["dir"])
        n = (u[1], -u[0])
        S = math.hypot(t["p1"][0] - t["p0"][0], t["p1"][1] - t["p0"][1])
        l1, l2 = t["l1"], t["l2"]
        d1 = (pairroute.per_layer(width, l1) + pairroute.per_layer(gap, l1)) / 2
        d2 = (pairroute.per_layer(width, l2) + pairroute.per_layer(gap, l2)) / 2
        dv = (self.via + self.via_gap) / 2
        s1, s2 = 0.5, 1.4
        if S < s2 + 0.5 - 1e-6:
            raise RouteError(f"twist too short ({S:.2f} mm)")
        P = lambda s, q: (t["p0"][0] + u[0] * s + n[0] * q, t["p0"][1] + u[1] * s + n[1] * q)  # noqa: E731
        sd = s2 - (d1 + dv)
        left_l1 = [P(0, d1), P(sd, d1), P(s2, -dv)]
        left_l2 = [P(s2, -dv), P(S, -d2)]
        right_l1 = [P(0, -d1), P(s1, -dv)]
        right_l2 = [P(s1, -dv), P(s1 + 2 * dv, dv), P(S, d2)]
        r = dv + self.via + self.return_clear
        return {"left_l1": left_l1, "left_l2": left_l2, "right_l1": right_l1, "right_l2": right_l2,
                "via_left": P(s2, -dv), "via_right": P(s1, -dv),
                "returns": [P((s1 + s2) / 2, r), P((s1 + s2) / 2, -r)],
                "len_left": pairroute.length(left_l1) + pairroute.length(left_l2),
                "len_right": pairroute.length(right_l1) + pairroute.length(right_l2)}

    def _full(self, name):
        """A net name as the board knows it (a sheet-local net carries its path)."""
        names = self.__dict__.get("_names")
        if names is None:
            names = self._names = {str(k) for k in self.b.GetNetsByName().keys()}
        if name in names:
            return name
        hits = [k for k in names if k.endswith("/" + name)]
        if len(hits) != 1:
            raise RouteError(f"net {name}: {len(hits)} matches on the board")
        return hits[0]

    TWIST_LEN = 1.9      # mm along the travel direction

    def _astar(self, grid, free, vfree, start, goal):
        L = len(free)
        R = self.R
        ny, nx = grid.ny, grid.nx
        gk, gy, gx, gd, need = goal
        vc = self.via_cost

        greed = self.greed

        def h(k, y, x, f):
            return greed * _h(k, y, x, f)

        def _h(k, y, x, f):
            dx, dy = abs(x - gx), abs(y - gy)
            d = max(dx, dy) + (SQ2 - 1) * min(dx, dy)
            if f == need:
                return d + (vc if k != gk else 0.0)
            # a twist still to come costs 1.5 vias and changes layer; on two layers it lands on the other one
            return d + 1.5 * vc + (vc if L == 2 and k == gk else 0.0)

        def key(k, y, x, d, r, f):
            return (((((k * ny + y) * nx + x) * 8 + d) * R) + r) * 2 + f

        sk, sy, sx, sd = start
        s0 = (sk, sy, sx, sd, 0, 0)
        best = {key(*s0): 0.0}
        prev = {}
        heap = [(h(sk, sy, sx, 0), 0.0, s0)]
        closed = set()
        n = 0
        while heap:
            f_, gc, s = heapq.heappop(heap)
            ks = key(*s)
            if ks in closed:
                continue
            closed.add(ks)
            n += 1
            if n > self.max_expand:
                self._why = f"search limit of {self.max_expand} cells reached"
                return None
            k, y, x, d, r, fl = s
            if k == gk and y == gy and x == gx and d == gd and r == R - 1 and fl == need:
                out = [s]
                while ks in prev:
                    s = prev[ks]
                    ks = key(*s)
                    out.append(s)
                return out[::-1]
            dx0, dy0 = DIRS[d]
            step0 = SQ2 if dx0 and dy0 else 1.0
            nxt = []
            moves = [(d, min(r + 1, R - 1), 0.0)]
            if r == R - 1:
                moves += [((d + 1) % 8, 0, self.turn_cost), ((d - 1) % 8, 0, self.turn_cost)]
            for dd, rr, extra in moves:
                dx, dy = DIRS[dd]
                yy, xx = y + dy, x + dx
                if 0 <= yy < ny and 0 <= xx < nx and free[k][yy, xx]:
                    nxt.append(((k, yy, xx, dd, rr, fl), (SQ2 if dx and dy else 1.0) + extra))
            if r == R - 1 and vfree[y, x]:
                for kk in range(L):
                    if kk != k and free[kk][y, x]:
                        nxt.append(((kk, y, x, d, 0, fl), vc))
                if fl < need:                  # the twist: a layer change that also swaps P and N
                    K = int(math.ceil(self.TWIST_LEN / (self.g * step0)))
                    yy, xx = y + dy0 * K, x + dx0 * K
                    if 0 <= yy < ny and 0 <= xx < nx and all(vfree[y + dy0 * j, x + dx0 * j] for j in range(K + 1)):
                        for kk in range(L):
                            if kk != k and free[kk][yy, xx]:
                                nxt.append(((kk, yy, xx, d, 0, 1), 1.5 * vc + K * step0))
            for ns, c in nxt:
                ng = gc + c
                kn = key(*ns)
                if ng < best.get(kn, math.inf):
                    best[kn] = ng
                    prev[kn] = s
                    heapq.heappush(heap, (ng + h(ns[0], ns[1], ns[2], ns[5]), ng, ns))
        return None

    def _polyline(self, grid, path, a, z):
        """Cell path -> centreline pieces [[(layer, [points]), ...], ...] split at each twist (one vertex per turn,
        the ends moved onto the heads exactly) and the twists [{'p0', 'p1', 'dir', 'l1', 'l2'}]."""
        parts, twists = [], []
        segs = []
        pts = [grid.xy(path[0][2], path[0][1])]
        for s0, s1 in zip(path, path[1:]):
            k0, y0, x0, d0, _, f0 = s0
            k1, y1, x1, d1, _, f1 = s1
            q0 = grid.xy(x0, y0)
            if f1 != f0:                       # twist: close this piece at q0, the next starts at q1
                if pts[-1] != q0:
                    pts.append(q0)
                segs.append((self.layers[k0], pts))
                parts.append(segs)
                twists.append({"p0": q0, "p1": grid.xy(x1, y1), "dir": d0,
                               "l1": self.layers[k0], "l2": self.layers[k1]})
                segs = []
                pts = [grid.xy(x1, y1)]
                continue
            if k1 != k0:                       # via: close this layer's run at the shared point
                if pts[-1] != q0:
                    pts.append(q0)
                segs.append((self.layers[k0], pts))
                pts = [q0]
                continue
            if d1 != d0 and pts[-1] != q0:
                pts.append(q0)
        last = path[-1]
        pts.append(grid.xy(last[2], last[1]))
        segs.append((self.layers[last[0]], pts))
        parts.append(segs)
        parts = [[(lay, pairroute._dedupe(p, 1e-6)) for lay, p in sg] for sg in parts]
        # head a sits on a cell (the grid was aligned to it); move the far end onto head z
        segs = parts[-1]
        lay, p = segs[-1]
        e = (z.pt[0] - p[-1][0], z.pt[1] - p[-1][1])
        hz = unit(z.heading)
        lat = (hz[1], -hz[0])
        el = e[0] * lat[0] + e[1] * lat[1]
        if len(p) >= 2 and abs(el) > 1e-9:
            old = p[-2]
            new = (old[0] + lat[0] * el, old[1] + lat[1] * el)
            p[-2] = new
            if len(p) == 2 and len(segs) >= 2:        # the last run starts at a via: move the via with it
                segs[-2][1][-1] = new
            elif len(p) == 2 and len(parts) >= 2:     # ... or at a twist: move the twist's end with it
                twists[-1]["p1"] = new
        p[-1] = z.pt
        parts[0][0][1][0] = a.pt
        parts = [[(lay, pairroute._dedupe(pp, 1e-6)) for lay, pp in sg if len(pairroute._dedupe(pp, 1e-6)) >= 2]
                 for sg in parts]
        return parts, twists
