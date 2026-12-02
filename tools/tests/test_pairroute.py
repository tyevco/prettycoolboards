"""pairroute: pair geometry (spacing, skew, serpentine length) and a routed pair that passes KiCad's DRC with the
drugen pair rules."""

import json
import math
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import drugen  # noqa: E402
import pairroute as pr  # noqa: E402

W, G = 0.12, 0.15


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _min_dist(line_a, line_b):
    return min(_seg_dist(p, a, b) for p in line_a for a, b in zip(line_b, line_b[1:]))


def test_offset_straight_and_corner():
    c = [(0, 0), (10, 0), (15, 5)]                      # a 45-degree turn
    p, n = pr.offset(c, 0.135), pr.offset(c, -0.135)
    assert p[0] == pytest.approx((0, -0.135))           # left of travel = up on screen (y down)
    assert n[0] == pytest.approx((0, 0.135))
    assert _min_dist(p, n) == pytest.approx(0.27, abs=1e-6)
    with pytest.raises(ValueError):
        pr.offset([(0, 0), (10, 0), (0, 0.1)], 0.1)     # doubles back


def test_plan_balances_skew():
    segs = [("F.Cu", [(0, 0), (20, 0), (25, 5), (25, 25)])]     # a 90-degree turn in two 45s
    raw_p = pr.length(pr.offset(segs[0][1], (W + G) / 2))
    raw_n = pr.length(pr.offset(segs[0][1], -(W + G) / 2))
    assert abs(raw_p - raw_n) > 0.05                    # corners skew the pair...
    plan = pr.plan_pair(segs, W, G, skew_tol=0.01)
    assert abs(plan["skew"]) <= 0.011                   # ...and the deskew bumps take it out
    p, n = plan["p"][0][1], plan["n"][0][1]
    assert _min_dist(p, n) >= W + G - 1e-6              # never closer than the pair pitch


def test_layer_change_widens_to_via_pitch():
    segs = [("F.Cu", [(0, 0), (10, 0)]), ("In3.Cu", [(10, 0), (20, 0)])]
    plan = pr.plan_pair(segs, W, G, via=0.45, via_gap=0.3)
    (pv, nv, c, nrm), = plan["vias"]
    assert math.dist(pv, nv) == pytest.approx(0.75)    # via + via_gap
    assert c == pytest.approx((10, 0))
    assert plan["p"][0][1][-1] == pytest.approx(pv) and plan["p"][1][1][0] == pytest.approx(pv)
    with pytest.raises(ValueError):
        pr.plan_pair([("F.Cu", [(0, 0), (10, 0)]), ("B.Cu", [(11, 0), (20, 0)])], W, G)


def test_serpentine_adds_length_without_skew():
    c = [(0, 0), (60, 0)]
    s = pr.serpentine(c, 4.0, amp_max=1.5, pitch=2.0, corner=0.4)
    assert pr.length(s) == pytest.approx(64.0, abs=1e-3)
    plan = pr.plan_pair([("F.Cu", s)], W, G, skew_tol=0.005)
    assert abs(plan["skew"]) <= 0.006
    assert _min_dist(plan["p"][0][1], plan["n"][0][1]) >= W + G - 1e-6
    with pytest.raises(ValueError):
        pr.serpentine([(0, 0), (5, 0)], 10.0, amp_max=1.0, pitch=2.0, corner=0.4)


def test_fence_points_sit_outside_the_pair():
    segs = [("F.Cu", [(0, 0), (20, 0)])]
    f = pr.fence_points(segs, (W + G) / 2 + W / 2, via=0.45, clear=0.25, pitch=2.0)
    assert f and all(abs(abs(y) - ((W + G) / 2 + W / 2 + 0.225 + 0.25)) < 1e-9 for _, y in f)


pcbnew = pytest.importorskip("pcbnew")
import pcbgen  # noqa: E402


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_routed_pair_passes_drc(tmp_path):
    bb = pcbgen.BoardBuilder(copper_layers=6)
    bb.rules(track=0.12, clearance=0.12, via=0.45, via_drill=0.25)
    bb.polyline(pcbnew.Edge_Cuts, [(-5, -10), (80, -10), (80, 40), (-5, 40)])
    b = bb.board
    centre = [(0, 0), (20, 0), (25, 5), (25, 15)]
    centre = pr.serpentine(centre, 3.0, amp_max=1.5, pitch=2.0, corner=0.4)
    segs = [("F.Cu", centre), ("In3.Cu", [(25, 15), (25, 25), (30, 30), (70, 30)])]
    res = pr.route_pair(b, "H1_D0_P", "H1_D0_N", segs, W, G, via=0.45, drill=0.25, via_gap=0.3, gnd="GND",
                        fence_pitch=2.0, skew_tol=0.02)
    assert abs(res["skew"]) <= 0.021
    assert pr.net_length(b, "H1_D0_P") == pytest.approx(res["len_p"], abs=1e-3)
    assert pr.net_length(b, "H1_D0_N") == pytest.approx(res["len_n"], abs=1e-3)
    assert all(t.IsLocked() for t in res["items"])
    path = str(tmp_path / "pair.kicad_pcb")
    bb.save(path, fill=False)
    pro = path.replace(".kicad_pcb", ".kicad_pro")
    pcbgen.write_project_rules(pro, min_track_width=0.1, min_clearance=0.1, min_via_diameter=0.4,
                               min_through_hole_diameter=0.2)
    pcbgen.write_project_netclasses(pro, [("Default", [], 0.12, 0.12, 0.45, 0.25, None),
                                          ("HDMI", ["H1_D0_P", "H1_D0_N"], W, 0.12, 0.45, 0.25, (W, G, 0.3))])
    drugen.write(path.replace(".kicad_pcb", ".kicad_dru"), [
        drugen.pair("HDMI", "H1_*", gap=(G - 0.01, G, G + 0.01), uncoupled_max=6.0, skew_max=0.05)])
    rpt = str(tmp_path / "drc.json")
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "-o", rpt, path],
                   capture_output=True, text=True, check=False)
    with open(rpt, encoding="utf-8") as f:
        types = [v["type"] for v in json.load(f).get("violations", [])]
    bad = {"clearance", "hole_clearance", "diff_pair_gap_out_of_range", "diff_pair_uncoupled_length_too_long",
           "skew_out_of_range", "tracks_crossing", "shorting_items", "drill_out_of_range", "via_diameter"}
    assert not bad & set(types), sorted(set(types))
