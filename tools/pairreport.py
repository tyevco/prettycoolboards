"""Measure the differential pairs of a routed board, and write the pair report and the pair rules from them.

    import pairreport
    pairs = [pairreport.Pair("H1_D0", "/Video/H1_D0_P", "/Video/H1_D0_N", "HDMI"), ...]
    rows = pairreport.measure(board, pairs)
    problems = pairreport.check(rows, gap={"HDMI": {"F.Cu": 0.18, "In3.Cu": 0.325}}, skew_max={"HDMI": 0.05})
    pairreport.write_md(path, "board: pair report", rows, notes=[...], groups={"H1": ["H1_D0", ...]})
    rules = pairreport.dru_rules(pairs, gap_window={...}, uncoupled_max={...}, skew_max={...})

What it measures per pair, on the saved board:
* P and N length (pad to pad, via runs included: pairroute.net_length) and the skew P - N;
* the length on each copper layer (mean of P and N);
* the coupled gap per layer: the edge-to-edge spacing of every P segment against every N segment on the same layer
  that runs parallel to it (within 1 degree, any direction) over more than `min_overlap` mm, less than `max_gap`
  apart, i.e. the pair's straight
  coupled runs. Deskew bumps, fan-outs and twists are shorter than that, so they do not count.

check() turns the rows into problems: a coupled gap off its layer's target by more than `tol`; too much uncoupled
length (pair copper not in a coupled run: fan-outs at pad pitch, flow-through parts, twists), against the class's
budget, or without one a layer carrying pair copper but no coupled run; a skew over the class's limit, taken over a
whole chain when the pair continues through AC caps under another name (the receiver sees the chain's sum).
A run farther apart than `loose` times its layer's target is not a badly spaced coupled run but two separate
escapes (pads at their pitch), and counts as uncoupled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pcbnew

import drugen
import pairroute


@dataclass
class Pair:
    name: str
    p_net: str
    n_net: str
    cls: str


@dataclass
class Row:
    pair: Pair
    len_p: float
    len_n: float
    by_layer: dict = field(default_factory=dict)      # layer -> mean length of P and N there (mm)
    gaps: dict = field(default_factory=dict)          # layer -> [coupled gaps] (mm)
    runs: dict = field(default_factory=dict)          # layer -> [(gap, overlap length)] (mm)
    cover: dict = field(default_factory=dict)         # layer -> [(gap to the other net, length)] along both nets

    @property
    def skew(self):
        return self.len_p - self.len_n


def _segs(b, net):
    out = {}
    for t in b.GetTracks():
        if t.GetNetname() == net and t.Type() == pcbnew.PCB_TRACE_T:
            a, c = t.GetStart(), t.GetEnd()
            out.setdefault(b.GetLayerName(t.GetLayer()), []).append(
                ((pcbnew.ToMM(a.x), pcbnew.ToMM(a.y)), (pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)), pcbnew.ToMM(t.GetWidth())))
    return out


def coupled_gaps(segs_p, segs_n, min_overlap=1.0, max_angle=1.0, max_gap=1.0):
    """Edge gaps between parallel P / N segments (lists of ((x, y), (x, y), width)) that overlap along their direction
    by more than `min_overlap` mm and whose edges are less than `max_gap` mm apart (farther, they are not coupled)."""
    return [g for g, _ in coupled_runs(segs_p, segs_n, min_overlap, max_angle, max_gap)]


def coupled_runs(segs_p, segs_n, min_overlap=1.0, max_angle=1.0, max_gap=1.0):
    """coupled_gaps() with each run's overlap length: [(edge gap, overlap)] (mm)."""
    gaps = []
    cos_max = math.cos(math.radians(max_angle))
    for (a, b, wp) in segs_p:
        ux, uy = b[0] - a[0], b[1] - a[1]
        lp = math.hypot(ux, uy)
        if lp < min_overlap:
            continue
        ux, uy = ux / lp, uy / lp
        for (c, d, wn) in segs_n:
            vx, vy = d[0] - c[0], d[1] - c[1]
            ln = math.hypot(vx, vy)
            if ln < min_overlap or abs(ux * vx + uy * vy) / ln < cos_max:
                continue
            # projections of N's ends on P's line
            t0 = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy
            t1 = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy
            lo, hi = max(0.0, min(t0, t1)), min(lp, max(t0, t1))
            if hi - lo <= min_overlap:
                continue
            dist = abs((c[0] - a[0]) * uy - (c[1] - a[1]) * ux)
            if dist - (wp + wn) / 2 < max_gap:
                gaps.append((dist - (wp + wn) / 2, hi - lo))
    return gaps


def cover(segs_a, segs_b, step=0.05, max_angle=1.0, max_gap=1.0):
    """Along each segment of net A, every `step` mm: the edge gap to the nearest segment of net B on the same layer
    that runs parallel to it (within `max_angle`) beside that point, or inf. [(gap, length)], the lengths summing to
    A's length. Unlike coupled_runs() it needs no long straight pieces, so a path of short grid steps, corners and
    diagonals counts as coupled, and a deskew bump or an escape does not."""
    out = []
    if not segs_a:
        return out
    cos_max = math.cos(math.radians(max_angle))
    if segs_b:
        B = np.array([[c[0], c[1], d[0], d[1], w] for c, d, w in segs_b], float)
        bv = B[:, 2:4] - B[:, 0:2]
        bl = np.hypot(bv[:, 0], bv[:, 1])
        ok = bl > 1e-9
        B, bv, bl = B[ok], bv[ok], bl[ok]
        bu = bv / bl[:, None]
    for a, c, wa in segs_a:
        la = math.dist(a, c)
        if la < 1e-9:
            continue
        n = max(1, int(round(la / step)))
        if not segs_b or not len(B):
            out.append((math.inf, la))
            continue
        ua = ((c[0] - a[0]) / la, (c[1] - a[1]) / la)
        par = np.abs(bu[:, 0] * ua[0] + bu[:, 1] * ua[1]) >= cos_max
        if not par.any():
            out.append((math.inf, la))
            continue
        Bp, bup, blp = B[par], bu[par], bl[par]
        s = (np.arange(n) + 0.5) / n * la
        px = a[0] + ua[0] * s
        py = a[1] + ua[1] * s
        rx = px[:, None] - Bp[None, :, 0]
        ry = py[:, None] - Bp[None, :, 1]
        tt = rx * bup[None, :, 0] + ry * bup[None, :, 1]
        dist = np.abs(rx * bup[None, :, 1] - ry * bup[None, :, 0]) - (wa + Bp[None, :, 4]) / 2
        dist = np.where((tt >= 0) & (tt <= blp[None, :]) & (dist < max_gap), dist, np.inf)
        g = dist.min(axis=1)
        for x in g:
            out.append((float(x), la / n))
    return out


def measure(b, pairs, min_overlap=1.0, max_gap=1.0):
    rows = []
    for pr in pairs:
        sp, sn = _segs(b, pr.p_net), _segs(b, pr.n_net)
        row = Row(pr, pairroute.net_length(b, pr.p_net), pairroute.net_length(b, pr.n_net))
        for lay in sorted(set(sp) | set(sn)):
            lens = [sum(math.dist(a, c) for a, c, _ in s.get(lay, [])) for s in (sp, sn)]
            row.by_layer[lay] = sum(lens) / 2
            row.runs[lay] = coupled_runs(sp.get(lay, []), sn.get(lay, []), min_overlap, max_gap=max_gap)
            row.gaps[lay] = [g for g, _ in row.runs[lay]]
            a_, b_ = sp.get(lay, []), sn.get(lay, [])
            row.cover[lay] = [(g, w / 2) for g, w in cover(a_, b_, max_gap=max_gap) + cover(b_, a_, max_gap=max_gap)]
        rows.append(row)
    return rows


def uncoupled_length(row, gap, loose=2.0):
    """A pair's copper not running beside its partner (mm, mean of P and N), over the layers `gap` ({layer: target})
    names: along each net, the stretches with no parallel partner within `loose` x target (cover())."""
    total = 0.0
    for lay, g in gap.items():
        if lay in row.cover:
            total += sum(w for x, w in row.cover[lay] if x > loose * g)
        else:
            cov = sum(o for x, o in row.runs.get(lay, []) if x <= loose * g)
            total += max(0.0, row.by_layer.get(lay, 0.0) - cov)
    return total


def check(rows, gap=None, skew_max=None, tol=0.005, min_coupled=2.0, uncoupled_max=None, loose=2.0, chains=None,
          hop_skew_max=None):
    """Problems, one string each:
    * a coupled run (within `loose` x target) whose gap is off `gap[cls][layer]` by more than `tol` mm;
    * with `uncoupled_max[cls]`: more uncoupled length than that (uncoupled_length()); without: a layer carrying more
      than `min_coupled` mm of a pair with no coupled run on it;
    * a skew over `skew_max[cls]`. `chains` ({chain: [pair names]}) joins the pairs of one signal through AC caps:
      the chain's summed skew is checked against the class limit, and each of its pairs only against
      `hop_skew_max[cls]` (if given)."""
    problems = []
    member = {}
    for c, names in (chains or {}).items():
        if len(names) > 1:
            for n in names:
                member[n] = c
    for r in rows:
        want = (gap or {}).get(r.pair.cls, {})
        for lay, g in want.items():
            gs = [x for x, _ in r.runs.get(lay, [])] if r.runs else r.gaps.get(lay, [])
            gs = [x for x in gs if x <= loose * g]
            if not gs:
                if uncoupled_max is None and r.by_layer.get(lay, 0.0) > min_coupled:
                    problems.append(f"{r.pair.name}: {r.by_layer[lay]:.1f} mm on {lay} with no coupled run")
                continue
            if min(gs) < g - tol or max(gs) > g + tol:
                problems.append(f"{r.pair.name}: {lay} gap {min(gs):.3f}..{max(gs):.3f}, want {g}")
        um = (uncoupled_max or {}).get(r.pair.cls)
        if um is not None:
            u = uncoupled_length(r, want, loose)
            if u > um:
                problems.append(f"{r.pair.name}: {u:.1f} mm uncoupled ({r.pair.cls} allows {um})")
        if r.pair.name in member:
            lim = (hop_skew_max or {}).get(r.pair.cls)
        else:
            lim = (skew_max or {}).get(r.pair.cls)
        if lim is not None and abs(r.skew) > lim + 1e-6:
            what = f"hop of {member[r.pair.name]} " if r.pair.name in member else ""
            problems.append(f"{r.pair.name}: {what}skew {r.skew:+.3f} mm ({r.pair.cls} allows {lim})")
    by = {r.pair.name: r for r in rows}
    for c, names in (chains or {}).items():
        rs = [by[n] for n in names if n in by]
        if len(names) < 2 or len(rs) < len(names):
            continue
        lim = (skew_max or {}).get(rs[0].pair.cls)
        s = sum(x.skew for x in rs)
        if lim is not None and abs(s) > lim + 1e-6:
            problems.append(f"{c}: chain skew {s:+.3f} mm over {' + '.join(names)} ({rs[0].pair.cls} allows {lim})")
    return problems


def write_md(path, title, rows, notes=(), groups=None, layers=("F.Cu", "In3.Cu", "B.Cu"), chains=None, gap=None,
             loose=2.0):
    """The report: a table per pair (lengths, skew, with `gap` ({cls: {layer: target}}) the uncoupled length, then
    the length and coupled gap range per layer), then the length spread of each group (e.g. the lanes of an HDMI
    head), then each chain's summed skew (pairs joined through AC caps)."""
    lines = [f"# {title}", ""] + list(notes) + [""]
    head = "| Pair | Class | P mm | N mm | Skew mm |" + (" Uncoupled mm |" if gap else "") + \
        "".join(f" {lay} mm | {lay} gap mm |" for lay in layers)
    lines += [head, "|" + "---|" * (5 + (1 if gap else 0) + 2 * len(layers))]
    for r in rows:
        cells = [r.pair.name, r.pair.cls, f"{r.len_p:.2f}", f"{r.len_n:.2f}", f"{r.skew:+.3f}"]
        if gap:
            cells.append(f"{uncoupled_length(r, gap.get(r.pair.cls, {}), loose):.2f}")
        for lay in layers:
            gs = r.gaps.get(lay, [])
            cells += [f"{r.by_layer.get(lay, 0.0):.2f}", f"{min(gs):.3f}..{max(gs):.3f}" if gs else "-"]
        lines.append("| " + " | ".join(cells) + " |")
    if groups:
        by = {r.pair.name: (r.len_p + r.len_n) / 2 for r in rows}
        lines += ["", "| Group | Pairs | Length spread mm |", "|---|---|---|"]
        for g, names in sorted(groups.items()):
            v = [by[n] for n in names if n in by]
            if v:
                lines.append(f"| {g} | {len(v)} | {max(v) - min(v):.2f} |")
    multi = {c: n for c, n in (chains or {}).items() if len(n) > 1}
    if multi:
        sk = {r.pair.name: r.skew for r in rows}
        lines += ["", "| Chain | Pairs | Skew mm |", "|---|---|---|"]
        for c, names in sorted(multi.items()):
            if all(n in sk for n in names):
                lines.append(f"| {c} | {' + '.join(names)} | {sum(sk[n] for n in names):+.3f} |")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def dru_rules(pairs, gap_window, uncoupled_max=None, skew_max=None, pattern=lambda p: f"*{p.name}_*", chains=None,
              hop_skew_max=None):
    """drugen rules, one per pair: the class's gap window (min, opt, max), its uncoupled-length cap and skew cap. A
    pair that is one hop of a chain (`chains`, as in check()) gets `hop_skew_max[cls]` instead: KiCad cannot sum a
    skew over nets joined by a capacitor, so the chain's own total is check()'s job."""
    hops = {n for names in (chains or {}).values() if len(names) > 1 for n in names}
    rules = []
    for p in pairs:
        sk = (hop_skew_max if p.name in hops else skew_max) or {}
        rules.append(drugen.pair(p.name, pattern(p), gap=gap_window.get(p.cls),
                                 uncoupled_max=(uncoupled_max or {}).get(p.cls),
                                 skew_max=sk.get(p.cls)))
    return rules


# the solid planes beside each routing layer of the KVM's 6-layer stack (F / GND / plane / In3 / GND / B)
REFS = {"F.Cu": ("In1.Cu",), "In3.Cu": ("In2.Cu", "In4.Cu"), "B.Cu": ("In4.Cu",)}


def _holes(b):
    """(x, y, pad radius) mm of every plated hole: vias and through-hole pads."""
    out = []
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            out.append((pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y), pcbnew.ToMM(t.GetWidth()) / 2))
    for fp in b.GetFootprints():
        for pd in fp.Pads():
            if pd.GetDrillSize().x > 0:
                bb = pd.GetBoundingBox()
                out.append((pcbnew.ToMM(pd.GetPosition().x), pcbnew.ToMM(pd.GetPosition().y),
                            pcbnew.ToMM(max(bb.GetWidth(), bb.GetHeight())) / 2))
    return np.array(out, float) if out else np.zeros((0, 3))


def reference_gaps(b, pairs, refs=None, net="GND", step=0.25, edge=0.2, hole_clear=0.35):
    """Where a pair runs without its reference plane: [(pair, layer, ref layer, mm, (x, y) of the first miss)], mm
    being the mean over P and N. Along every P / N track, each `step` mm, the points under the track's centre and
    under both its edges widened by `edge` must lie in the filled copper of a `net` zone on each of the layer's
    reference layers (`refs`, default REFS). A split or a void under a pair (a supply island, a slot of antipads)
    breaks its return path. Points within `hole_clear` mm (plus the half width) of a plated hole's pad are left out:
    the pair's own vias and pins, and a connector's pins, have antipads by nature. Run it on a board whose zones are
    filled."""
    refs = refs or REFS
    zones = {}
    for z in b.Zones():
        if z.GetNetname() != net or z.GetIsRuleArea():
            continue
        for lay in z.GetLayerSet().CuStack():
            zones.setdefault(b.GetLayerName(lay), []).append((z, lay))
    H = _holes(b)
    found = {}
    for pr in pairs:
        for netname in (pr.p_net, pr.n_net):
            for lay, segs in _segs(b, netname).items():
                for rl in refs.get(lay, ()):
                    zl = zones.get(rl, [])
                    for a, c, w in segs:
                        la = math.dist(a, c)
                        if la < 1e-9:
                            continue
                        n = max(1, int(round(la / step)))
                        ux, uy = (c[0] - a[0]) / la, (c[1] - a[1]) / la
                        lat = w / 2 + edge
                        for k in range(n):
                            s_ = (k + 0.5) / n * la
                            x, y = a[0] + ux * s_, a[1] + uy * s_
                            if len(H) and (np.hypot(H[:, 0] - x, H[:, 1] - y) - H[:, 2] < hole_clear + lat).any():
                                continue
                            pts = ((x, y), (x - uy * lat, y + ux * lat), (x + uy * lat, y - ux * lat))
                            if all(any(z.HitTestFilledArea(zlay, pcbnew.VECTOR2I(pcbnew.FromMM(px), pcbnew.FromMM(py)))
                                       for z, zlay in zl) for px, py in pts):
                                continue
                            key = (pr.name, lay, rl)
                            m, f = found.get(key, (0.0, None))
                            found[key] = (m + la / n / 2, f or (round(x, 2), round(y, 2)))
    return [(k[0], k[1], k[2], m, f) for k, (m, f) in found.items()]
