"""pcbgen.exposed_pads / exposed_pad_vias: a QFN's centre pad is found (and a resistor's end pads are not); KiCad's
_ThermalVias variant counts its own via pads, the plain variant has none until board vias are put in the pad."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import pcbgen  # noqa: E402

QFN = "Package_DFN_QFN:Texas_RGZ0048A_VQFN-48-1EP_7x7mm_P0.5mm_EP5.15x5.15mm"


def _board():
    bb = pcbgen.BoardBuilder(copper_layers=4)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (40, 0), (40, 20), (0, 20)])
    b = bb.board
    gnd = pcbnew.NETINFO_ITEM(b, "GND")
    b.Add(gnd)
    parts = (("U1", QFN, 10), ("U2", QFN + "_ThermalVias", 25), ("R1", "Resistor_SMD:R_1206_3216Metric", 35))
    for ref, name, x in parts:
        fp = bb.load_footprint(name)
        fp.SetReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(10)))
        b.Add(fp)
        for pd in fp.Pads():
            if pd.GetNumber() in ("49", "2"):
                pd.SetNet(gnd)
    return b, gnd


def test_exposed_pad_vias():
    b, gnd = _board()
    raw = pcbgen.exposed_pad_vias(b)
    # one row per part: the 1206's pads are not exposed pads, nor are the _ThermalVias variant's paste windows
    assert sorted((r[0], r[1]) for r in raw) == [("U1", "49"), ("U2", "49")], raw
    rows = {r[0]: r for r in raw}
    assert rows["U1"][1:] == ("49", "GND", 0)
    assert rows["U2"][3] >= 9                              # the _ThermalVias variant's own via pads
    for dx in (-1.0, 0.0, 1.0):
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(10 + dx), pcbnew.FromMM(10)))
        v.SetWidth(pcbnew.FromMM(0.5))
        v.SetDrill(pcbnew.FromMM(0.3))
        v.SetNet(gnd)
        b.Add(v)
    rows = {r[0]: r for r in pcbgen.exposed_pad_vias(b)}
    assert rows["U1"][3] == 3
    # a fan-out via just beside the pad (its edge is 2.575 mm from the centre) counts; one 2 mm away does not
    for x in (10 + 2.9, 10 + 4.6):
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(10)))
        v.SetWidth(pcbnew.FromMM(0.5))
        v.SetDrill(pcbnew.FromMM(0.3))
        v.SetNet(gnd)
        b.Add(v)
    rows = {r[0]: r for r in pcbgen.exposed_pad_vias(b)}
    assert rows["U1"][3] == 4
    # fanout_vias leaves a pad with its own via pads alone (U2's EP), and still serves U1's
    done, left = pcbgen.fanout_vias(b, "GND", pads=None)
    tracks = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    ep2 = next(pd for pd in b.FindFootprintByReference("U2").Pads()
               if pd.GetNumber() == "49" and pd.GetAttribute() == pcbnew.PAD_ATTRIB_SMD)
    assert not any(ep2.HitTest(t.GetStart()) or ep2.HitTest(t.GetEnd()) for t in tracks)
    assert ep2 not in left
