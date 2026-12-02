"""KiCad custom design rules (.kicad_dru) from Python, for the constraints net classes cannot carry: the skew
inside a differential pair, the skew across a matched group of pairs (the TMDS lanes of one HDMI head), length
windows, the uncoupled length of a pair, and extra clearance around a class.

KiCad's DRC enforces the file (the `diff_pair_*`, `skew_out_of_range` and `length_out_of_range` checks are errors
in the generated projects), so a release that violates a pair rule stops like any other DRC error.

    rules = [drugen.pair("HDMI1", "H1_*", gap=(0.14, 0.15, 0.16), uncoupled_max=3.0, skew_max=0.1),
             drugen.matched("HDMI1 lanes", ["H1_D0_P", "H1_D0_N", ...], skew_max=1.0)]
    drugen.write(path_to_kicad_dru, rules)

The file sits next to the board as `<project>.kicad_dru`. Net names in conditions are matched as KiCad writes them
(a net local to a sheet carries its path: '/Bridge: .../H1_D0_P'); a pattern is a KiCad wildcard (`*`, `?`).

KiCad 10 behaviour the rules have to live with (found on the KVM bridge, 2026-12-02):

* A rule file KiCad cannot parse is dropped **silently**: kicad-cli then checks no custom rule at all. The layer
  keywords `outer` / `inner` must be bare; quoted ("outer") they break the whole file. rule() writes them bare.
* The diff-pair coupling check takes **one** gap window per pair. A `(layer ...)` clause, or a layer test in the
  condition, only picks which rule a pair gets (from one of its segments); it does not give a window per layer.
* Two `skew` constraints on the same net do not stack: the later rule wins. Check a matched group with length()
  windows when its nets also have a within-pair skew rule.
"""

from __future__ import annotations


def _mm(v):
    return f"{v:g}mm"


def _range(kind, rng):
    """(min, opt, max) with None for a missing bound -> '(constraint kind (min ..)(opt ..)(max ..))'."""
    lo, opt, hi = rng
    parts = []
    if lo is not None:
        parts.append(f"(min {_mm(lo)})")
    if opt is not None:
        parts.append(f"(opt {_mm(opt)})")
    if hi is not None:
        parts.append(f"(max {_mm(hi)})")
    if not parts:
        raise ValueError(f"{kind}: no bound given")
    return f"(constraint {kind} {' '.join(parts)})"


def _quote(s):
    if '"' in s:
        raise ValueError(f"a double quote in a rule string: {s!r}")
    return s


def _net_condition(nets):
    nets = list(nets)
    if not nets:
        raise ValueError("no nets")
    return " || ".join(f"A.NetName == '{_quote(n)}'" for n in nets)


def rule(name, condition, *constraints, layer=None):
    """A raw rule: `condition` is a KiCad DRC expression, each constraint a '(constraint ...)' string."""
    if not constraints:
        raise ValueError(f"rule {name!r} has no constraint")
    out = [f'(rule "{_quote(name)}"']
    if layer in ("outer", "inner"):                  # keywords: bare, or KiCad drops the whole file
        out.append(f"\t(layer {layer})")
    elif layer:
        out.append(f'\t(layer "{_quote(layer)}")')
    out.append(f'\t(condition "{_quote(condition)}")')
    out += [f"\t{c}" for c in constraints]
    return "\n".join(out) + ")"


def pair(name, pattern, width=None, gap=None, uncoupled_max=None, skew_max=None):
    """Rules for every differential pair whose nets match `pattern` (e.g. 'H1_*', which covers H1_D0_P/H1_D0_N...).
    `width` / `gap` are (min, opt, max) in mm; `uncoupled_max` caps the length a pair runs apart (mm);
    `skew_max` caps the length difference between the P and N net of each pair (mm)."""
    cond = f"A.inDiffPair('{_quote(pattern)}')"
    cons = []
    if width is not None:
        cons.append(_range("track_width", width))
    if gap is not None:
        cons.append(_range("diff_pair_gap", gap))
    if uncoupled_max is not None:
        cons.append(f"(constraint diff_pair_uncoupled (max {_mm(uncoupled_max)}))")
    if skew_max is not None:
        cons.append(f"(constraint skew (max {_mm(skew_max)}) (within_diff_pairs))")
    return rule(f"{name}: pair", cond, *cons)


def matched(name, nets, skew_max):
    """The nets of one matched group (all lanes of an HDMI head, both nets of each pair) differ in length by no more
    than `skew_max` mm."""
    return rule(f"{name}: matched", _net_condition(nets), f"(constraint skew (max {_mm(skew_max)}))")


def length(name, nets, lo=None, hi=None):
    """Each of `nets` is between `lo` and `hi` mm long (routed length, pad to pad)."""
    return rule(f"{name}: length", _net_condition(nets), _range("length", (lo, None, hi)))


def clearance(name, netclass, lo):
    """Copper of class `netclass` keeps `lo` mm from every other net's copper."""
    cond = f"A.NetClass == '{_quote(netclass)}' && A.Net != B.Net"
    return rule(f"{name}: clearance", cond, f"(constraint clearance (min {_mm(lo)}))")


def text(rules):
    return "(version 1)\n" + "\n".join(rules) + "\n"


def write(path, rules):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text(rules))
    return path
