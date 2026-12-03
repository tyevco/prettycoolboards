"""finish_route.anchor_end: a track entered part-way along is split, and both halves keep their copper."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import finish_route  # noqa: E402

MM = pcbnew.FromMM


def test_split_keeps_the_far_half():
    b = pcbnew.BOARD()
    net = pcbnew.NETINFO_ITEM(b, "VBAT")
    b.Add(net)
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(MM(0), MM(0)))
    t.SetEnd(pcbnew.VECTOR2I(MM(10), MM(0)))
    t.SetWidth(MM(2.0))
    t.SetLayer(pcbnew.B_Cu)
    t.SetNet(net)
    t.SetLocked(True)
    b.Add(t)
    # a new track ends 0.3 mm off the trunk's centreline at x 4 (inside its copper)
    added = finish_route.anchor_end(b, net, pcbnew.VECTOR2I(MM(4), MM(0.3)), pcbnew.B_Cu, 0.3)
    segs = [x for x in b.GetTracks() if x.Type() == pcbnew.PCB_TRACE_T and x.GetWidth() == MM(2.0)]
    spans = sorted((pcbnew.ToMM(x.GetStart().x), pcbnew.ToMM(x.GetEnd().x)) for x in segs)
    assert spans == [(0.0, 4.0), (4.0, 10.0)]          # was [(0, 4), (4, 4)]: the far 6 mm vanished
    assert all(x.IsLocked() for x in segs)
    assert len(added) == 1 and pcbnew.ToMM(added[0].GetEnd().x) == 4.0


def test_unconnected_by_net(tmp_path):
    """Two resistors' pin 1 on one net, no copper between them: one open item on that net, near a pad; a track
    closes it."""
    import pcbgen
    bb = pcbgen.BoardBuilder(copper_layers=2)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (30, 0), (30, 20), (0, 20)])
    b = bb.board
    net = pcbnew.NETINFO_ITEM(b, "SIG")
    b.Add(net)
    for ref, x in (("R1", 5), ("R2", 25)):
        fp = bb.load_footprint("Resistor_SMD:R_0603_1608Metric")
        fp.SetReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(MM(x), MM(10)))
        b.Add(fp)
        next(p for p in fp.Pads() if p.GetNumber() == "1").SetNet(net)
    path = str(tmp_path / "t.kicad_pcb")
    pcbnew.SaveBoard(path, b)
    nets = finish_route.unconnected_by_net(path)
    assert list(nets) == ["SIG"] and len(nets["SIG"]) == 1
    x, y = nets["SIG"][0]
    assert abs(y - 10) < 1.0 and min(abs(x - 4.2), abs(x - 24.2)) < 1.0
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(MM(4.225), MM(10)))
    t.SetEnd(pcbnew.VECTOR2I(MM(24.225), MM(10)))
    t.SetWidth(MM(0.2))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNet(net)
    b.Add(t)
    pcbnew.SaveBoard(path, b)
    assert finish_route.unconnected_by_net(path) == {}
