"""pairreport: coupled gaps are found on runs in any direction (and not on short bumps or across layers), a pair drawn
by pairroute measures its own geometry, and check() flags a wrong gap, an uncoupled layer and a skew."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import pairreport  # noqa: E402
import pcbgen  # noqa: E402


def test_coupled_gaps_any_direction():
    s = math.sqrt(0.5)
    # a 45-degree run, 0.13 wide, centres 0.31 apart -> edge gap 0.18
    p = [((0, 0), (10 * s, 10 * s), 0.13)]
    n = [((0.31 * s, -0.31 * s), (0.31 * s + 10 * s, -0.31 * s + 10 * s), 0.13)]
    g = pairreport.coupled_gaps(p, n)
    assert len(g) == 1 and abs(g[0] - 0.18) < 1e-9
    # a perpendicular N segment and a too-short overlap do not count
    assert pairreport.coupled_gaps(p, [((0, 0), (5, -5), 0.13)]) == []
    assert pairreport.coupled_gaps([((0, 0), (10, 0), 0.13)], [((9.5, 0.3), (12, 0.3), 0.13)]) == []


def _track(b, net, layer, a, c, w):
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(a[0]), pcbnew.FromMM(a[1])))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(c[0]), pcbnew.FromMM(c[1])))
    t.SetWidth(pcbnew.FromMM(w))
    t.SetLayer(layer)
    t.SetNet(net)
    b.Add(t)


def test_measure_and_check(tmp_path):
    bb = pcbgen.BoardBuilder(copper_layers=6)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (40, 0), (40, 20), (0, 20)])
    b = bb.board
    nets = {}
    for n in ("A_P", "A_N", "B_P", "B_N"):
        ni = pcbnew.NETINFO_ITEM(b, n)
        b.Add(ni)
        nets[n] = ni
    in3 = b.GetLayerID("In3.Cu")
    # A: coupled on F.Cu at 0.18 (with a 0.3 deskew bump on N), and on In3 at 0.325
    _track(b, nets["A_P"], pcbnew.F_Cu, (0, 5), (20, 5), 0.13)
    _track(b, nets["A_N"], pcbnew.F_Cu, (0, 5.31), (8, 5.31), 0.13)
    for a, c in (((8, 5.31), (8.3, 5.61)), ((8.3, 5.61), (8.6, 5.61)), ((8.6, 5.61), (8.9, 5.31)),
                 ((8.9, 5.31), (20, 5.31))):
        _track(b, nets["A_N"], pcbnew.F_Cu, a, c, 0.13)
    _track(b, nets["A_P"], in3, (20, 10), (35, 10), 0.125)
    _track(b, nets["A_N"], in3, (20, 10.45), (35, 10.45), 0.125)
    # B: 10 mm on F.Cu, P and N 2 mm apart (not coupled), and 0.4 mm longer P
    _track(b, nets["B_P"], pcbnew.F_Cu, (0, 15), (10.4, 15), 0.13)
    _track(b, nets["B_N"], pcbnew.F_Cu, (0, 17), (10, 17), 0.13)
    path = str(tmp_path / "t.kicad_pcb")
    pcbnew.SaveBoard(path, b)
    b = pcbnew.LoadBoard(path)
    pairs = [pairreport.Pair("A", "A_P", "A_N", "HDMI"), pairreport.Pair("B", "B_P", "B_N", "HDMI")]
    rows = pairreport.measure(b, pairs)
    a, bb_ = rows
    assert all(abs(g - 0.18) < 1e-6 for g in a.gaps["F.Cu"]) and a.gaps["F.Cu"]
    assert all(abs(g - 0.325) < 1e-6 for g in a.gaps["In3.Cu"])
    assert abs(a.by_layer["In3.Cu"] - 15) < 1e-6
    assert bb_.gaps["F.Cu"] == [] and abs(bb_.skew - 0.4) < 1e-6
    gap = {"HDMI": {"F.Cu": 0.18, "In3.Cu": 0.325}}
    problems = pairreport.check(rows, gap=gap, skew_max={"HDMI": 0.05})
    assert not any(p.startswith("A:") and "gap" in p for p in problems), problems
    # N's 0.3 mm bump: 2 x 0.3 x (sqrt 2 - 1) longer
    assert abs(a.skew + 2 * 0.3 * (math.sqrt(2) - 1)) < 1e-6
    assert any(p.startswith("A: skew -0.249") for p in problems)
    assert any("B: 10.2 mm on F.Cu with no coupled run" in p for p in problems)
    assert any(p.startswith("B: skew +0.400") for p in problems)
    bad = pairreport.check(rows, gap={"HDMI": {"F.Cu": 0.15}})
    assert any(p.startswith("A: F.Cu gap 0.180..0.180, want 0.15") for p in bad)
    md = pairreport.write_md(str(tmp_path / "r.md"), "t", rows, groups={"g": ["A", "B"]},
                             chains={"AB": ["A", "B"]})
    text = open(md).read()
    assert "| A | HDMI |" in text and "0.180..0.180" in text and "| g | 2 |" in text
    assert "| AB | A + B | +0.151 |" in text
    # with an uncoupled budget: B's 10.2 mm counts against it, A (all coupled) passes
    u = pairreport.check(rows, gap=gap, uncoupled_max={"HDMI": 6.0})
    assert any(p.startswith("B: 10.2 mm uncoupled (HDMI allows 6.0)") for p in u), u
    assert not any("no coupled run" in p or p.startswith("A:") for p in u), u
    # as one chain through AC caps: the sum (+0.151) is checked, each hop only against the hop limit
    c = pairreport.check(rows, skew_max={"HDMI": 0.05}, chains={"AB": ["A", "B"]}, hop_skew_max={"HDMI": 0.3})
    assert any(p.startswith("AB: chain skew +0.151") for p in c), c
    assert any(p.startswith("B: hop of AB skew +0.400") for p in c)
    assert not any(p.startswith("A:") for p in c), c
    rules = pairreport.dru_rules(pairs, {"HDMI": (0.16, None, 0.34)}, skew_max={"HDMI": 0.05},
                                 chains={"AB": ["A", "B"]}, hop_skew_max={"HDMI": 0.3})
    assert all("0.3mm" in r and "0.05mm" not in r for r in rules), rules


def test_escape_is_uncoupled_not_a_bad_gap(tmp_path):
    """A pair leaving connector pads at their pitch (0.87 mm edge gap for 1.4 mm), then coupled at 0.18: no gap
    problem, and the escape counts as uncoupled length."""
    bb = pcbgen.BoardBuilder(copper_layers=4)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (30, 0), (30, 20), (0, 20)])
    b = bb.board
    p, n = (pcbnew.NETINFO_ITEM(b, x) for x in ("E_P", "E_N"))
    b.Add(p)
    b.Add(n)
    _track(b, p, pcbnew.F_Cu, (5, 1), (5, 2.4), 0.13)              # escape: pads 1.0 mm apart
    _track(b, n, pcbnew.F_Cu, (6, 1), (6, 2.4), 0.13)
    _track(b, p, pcbnew.F_Cu, (5, 2.4), (5.345, 2.745), 0.13)      # converge to 0.31 pitch
    _track(b, n, pcbnew.F_Cu, (6, 2.4), (5.655, 2.745), 0.13)
    _track(b, p, pcbnew.F_Cu, (5.345, 2.745), (5.345, 15), 0.13)   # coupled at 0.18
    _track(b, n, pcbnew.F_Cu, (5.655, 2.745), (5.655, 15), 0.13)
    path = str(tmp_path / "e.kicad_pcb")
    pcbnew.SaveBoard(path, b)
    rows = pairreport.measure(pcbnew.LoadBoard(path), [pairreport.Pair("E", "E_P", "E_N", "HDMI")])
    assert any(abs(g - 0.87) < 1e-6 for g in rows[0].gaps["F.Cu"])
    gap = {"HDMI": {"F.Cu": 0.18}}
    assert pairreport.check(rows, gap=gap) == []
    u = pairreport.uncoupled_length(rows[0], gap["HDMI"])
    assert 1.4 + 0.45 < u < 1.4 + 0.5                              # escape + the converging diagonals
    assert pairreport.check(rows, gap=gap, uncoupled_max={"HDMI": 1.0})
    assert not pairreport.check(rows, gap=gap, uncoupled_max={"HDMI": 2.0})
    md = open(pairreport.write_md(str(tmp_path / "e.md"), "t", rows, gap=gap)).read()
    assert "| Uncoupled mm |" in md and f"| {u:.2f} |" in md


def test_reference_gaps(tmp_path):
    """A pair on In3 over solid GND on In2 and In4 has no gaps (its own via's antipad is left out); a +3V3 island
    cut into In2 under it is reported, on In2 only, about as long as the island is wide plus its clearance."""
    bb = pcbgen.BoardBuilder(copper_layers=6)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (40, 0), (40, 20), (0, 20)])
    b = bb.board
    nets = {}
    for n in ("R_P", "R_N", "GND", "+3V3"):
        nets[n] = pcbnew.NETINFO_ITEM(b, n)
        b.Add(nets[n])
    in2, in3, in4 = (b.GetLayerID(x) for x in ("In2.Cu", "In3.Cu", "In4.Cu"))
    _track(b, nets["R_P"], in3, (2, 10), (38, 10), 0.125)
    _track(b, nets["R_N"], in3, (2, 10.45), (38, 10.45), 0.125)
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(30), pcbnew.FromMM(10)))
    v.SetWidth(pcbnew.FromMM(0.45))
    v.SetDrill(pcbnew.FromMM(0.25))
    v.SetNet(nets["R_P"])
    b.Add(v)

    def zone(net, layer, pts, prio):
        z = pcbnew.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(net)
        z.SetAssignedPriority(prio)
        z.SetLocalClearance(pcbnew.FromMM(0.2))
        o = z.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        b.Add(z)
    whole = [(0, 0), (40, 0), (40, 20), (0, 20)]
    zone(nets["GND"], in2, whole, 0)
    zone(nets["GND"], in4, whole, 0)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pairs = [pairreport.Pair("R", "R_P", "R_N", "HDMI")]
    assert pairreport.reference_gaps(b, pairs) == []
    zone(nets["+3V3"], in2, [(10, 5), (15, 5), (15, 15), (10, 15)], 1)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    g = pairreport.reference_gaps(b, pairs)
    assert [(x[0], x[1], x[2]) for x in g] == [("R", "In3.Cu", "In2.Cu")], g
    # 5 mm island + 2 x 0.2 clearance, widened by the track's half width and edge margin on each side
    assert 5.4 < g[0][3] < 6.5 and 9 < g[0][4][0] < 10.5, g


def test_short_pieces_are_coupled_and_bumps_are_not():
    """A pair drawn in 0.4 mm grid steps is coupled all along (cover() samples, it needs no long straight runs); a
    deskew bump on N is not, and shows as uncoupled copper."""
    p = [((x, 0.0), (x + 0.4, 0.0), 0.13) for x in [i * 0.4 for i in range(25)]]
    n = [((x, 0.31), (x + 0.4, 0.31), 0.13) for x in [i * 0.4 for i in range(25)]]
    row = pairreport.Row(pairreport.Pair("S", "S_P", "S_N", "HDMI"), 10.0, 10.0, by_layer={"F.Cu": 10.0})
    row.cover["F.Cu"] = [(g, w / 2) for g, w in pairreport.cover(p, n) + pairreport.cover(n, p)]
    assert pairreport.uncoupled_length(row, {"F.Cu": 0.18}) < 1e-6
    assert pairreport.coupled_gaps(p, n) == []                     # no piece is long enough for a "run"
    # a 0.3 mm flat, 0.3 mm high bump on N between x 4 and 4.9
    n2 = [((0, 0.31), (4, 0.31), 0.13), ((4, 0.31), (4.3, 0.61), 0.13), ((4.3, 0.61), (4.6, 0.61), 0.13),
          ((4.6, 0.61), (4.9, 0.31), 0.13), ((4.9, 0.31), (10, 0.31), 0.13)]
    row.cover["F.Cu"] = [(g, w / 2) for g, w in pairreport.cover(p, n2) + pairreport.cover(n2, p)]
    u = pairreport.uncoupled_length(row, {"F.Cu": 0.18})
    # N's bump (2 x 0.424 + 0.3) and the 0.9 mm of P it leaves alone, each half into the mean: ~1.02 mm
    assert 0.95 < u < 1.1, u
