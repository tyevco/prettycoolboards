"""pairgrid: a pair routed around an obstacle between two QFNs passes KiCad's DRC with the pair rules, and so does
a pair whose heads disagree on polarity (routed with a twist); with twists off, the disagreement is refused."""

import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import drugen  # noqa: E402
import pairgrid  # noqa: E402
import pcbgen  # noqa: E402

W = {"F.Cu": 0.13, "In3.Cu": 0.125}
G = {"F.Cu": 0.18, "In3.Cu": 0.325}
QFN = "Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm"


def _board(swap=False):
    bb = pcbgen.BoardBuilder(copper_layers=6)
    bb.rules(track=0.13, clearance=0.15, via=0.45, via_drill=0.25)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (60, 0), (60, 40), (0, 40)])
    b = bb.board
    fps = {}
    for ref, x, y, rot in (("U1", 10, 20, 0), ("U2", 50, 20, 0), ("U3", 30, 20, 0)):
        fp = bb.load_footprint(QFN)
        fp.SetReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        fp.SetOrientationDegrees(rot)
        b.Add(fp)
        fps[ref] = fp
    nets = {}
    for n in ("A_P", "A_N", "GND"):
        ni = pcbnew.NETINFO_ITEM(b, n)
        b.Add(ni)
        nets[n] = ni
    pad = lambda ref, num: next(p for p in fps[ref].Pads() if p.GetNumber() == num)  # noqa: E731
    # east side of U1 (pins 25..36 run up), west side of U2 (pins 1..12 run down)
    pad("U1", "30").SetNet(nets["A_P"])
    pad("U1", "29").SetNet(nets["A_N"])
    pad("U2", "6" if swap else "5").SetNet(nets["A_P"])      # swap: U2's P and N trade places
    pad("U2", "5" if swap else "6").SetNet(nets["A_N"])
    return bb, b, pad


def _drc(bb, tmp_path):
    path = str(tmp_path / "pg.kicad_pcb")
    bb.save(path, fill=False)
    pro = path.replace(".kicad_pcb", ".kicad_pro")
    pcbgen.write_project_rules(pro, min_track_width=0.1, min_clearance=0.1, min_via_diameter=0.4,
                               min_through_hole_diameter=0.2)
    pcbgen.write_project_netclasses(pro, [("Default", [], 0.13, 0.15, 0.45, 0.25, None)])
    drugen.write(path.replace(".kicad_pcb", ".kicad_dru"), [
        drugen.pair("A", "A_*", gap=(0.17, None, 0.65), uncoupled_max=6.0, skew_max=0.05)])
    rpt = str(tmp_path / "drc.json")
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "-o", rpt, path],
                   capture_output=True, text=True, check=False)
    with open(rpt, encoding="utf-8") as f:
        vio = json.load(f).get("violations", [])
    bad = {"clearance", "hole_clearance", "diff_pair_gap_out_of_range", "diff_pair_uncoupled_length_too_long",
           "skew_out_of_range", "tracks_crossing", "shorting_items", "copper_edge_clearance", "unconnected_items"}
    found = [(v["type"], v["description"], [i["pos"] for i in v["items"]]) for v in vio if v["type"] in bad]
    assert not found, found


def test_pair_routes_around_an_obstacle_and_passes_drc(tmp_path):
    bb, b, pad = _board()
    a = pairgrid.escape(b, pad("U1", "30"), pad("U1", "29"), "F.Cu", W["F.Cu"], G["F.Cu"], name="U1")
    z = pairgrid.escape(b, pad("U2", "5"), pad("U2", "6"), "F.Cu", W["F.Cu"], G["F.Cu"], name="U2")
    assert a.p_left != z.p_left
    plan = pairgrid.PairRouter(b, layers=("F.Cu", "In3.Cu"), grid=0.1, margin=12.0).route("A_P", "A_N", a, z, W, G)
    assert not plan["twists"]
    assert abs(plan["skew"]) <= 0.021
    _drc(bb, tmp_path)


def test_polarity_mismatch_takes_a_twist_and_passes_drc(tmp_path):
    bb, b, pad = _board(swap=True)
    a = pairgrid.escape(b, pad("U1", "30"), pad("U1", "29"), "F.Cu", W["F.Cu"], G["F.Cu"])
    z = pairgrid.escape(b, pad("U2", "6"), pad("U2", "5"), "F.Cu", W["F.Cu"], G["F.Cu"])
    assert a.p_left == z.p_left
    with pytest.raises(pairgrid.RouteError, match="cross over"):
        pairgrid.PairRouter(b, allow_twist=False).route("A_P", "A_N", a, z, W, G)
    plan = pairgrid.PairRouter(b, layers=("F.Cu", "In3.Cu"), grid=0.1, margin=12.0).route("A_P", "A_N", a, z, W, G)
    assert len(plan["twists"]) == 1
    assert abs(plan["skew"]) <= 0.021
    _drc(bb, tmp_path)
