"""fpgen: exposed pads with paste windows and thermal vias, and card-edge gold fingers."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import fpgen  # noqa: E402

TO = pcbnew.ToMM


def _load(lib, name):
    io = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP)
    return io.FootprintLoad(lib, name)


def test_exposed_pad(tmp_path):
    fp = fpgen.Footprint("QFN_TEST", "test")
    fp.exposed_pad("41", 0, 0, 3.6, 3.6, paste_grid=(3, 3), paste_ratio=0.5, via_grid=(3, 3), via_pitch=1.1)
    lib = str(tmp_path / "t.pretty")
    fp.save(lib)
    f = _load(lib, "QFN_TEST")
    pads = list(f.Pads())
    copper = [p for p in pads if p.GetNumber() == "41" and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
    paste = [p for p in pads if p.GetNumber() == ""]
    vias = [p for p in pads if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    assert len(copper) == 1 and not copper[0].IsOnLayer(pcbnew.F_Paste)
    assert len(paste) == 9 and all(p.IsOnLayer(pcbnew.F_Paste) and not p.IsOnLayer(pcbnew.F_Cu) for p in paste)
    area = sum(TO(p.GetSize().x) * TO(p.GetSize().y) for p in paste)
    assert area / (3.6 * 3.6) == pytest.approx(0.5, rel=0.08)       # rounded corners take a little off
    assert len(vias) == 9 and all(v.GetNumber() == "41" for v in vias)
    assert all(not v.IsOnLayer(pcbnew.F_Mask) and not v.IsOnLayer(pcbnew.B_Mask) for v in vias)   # tented


def test_card_edge(tmp_path):
    a = [f"A{i}" for i in range(1, 13)]
    b = [f"B{i}" for i in range(1, 13)]
    fp = fpgen.Footprint("EDGE_TEST", "test")
    xs = fp.card_edge(a, b, pitch=1.0, key_after=4, key_gap=2.0, short=("B12",))
    assert xs[3] == 3.0 and xs[4] == 6.0                             # 1 mm pitch, 2 mm key after position 4
    lib = str(tmp_path / "t.pretty")
    fp.save(lib)
    f = _load(lib, "EDGE_TEST")
    pads = {p.GetNumber(): p for p in f.Pads()}
    assert len(pads) == 24
    assert pads["A1"].IsOnLayer(pcbnew.F_Cu) and not pads["A1"].IsOnLayer(pcbnew.B_Cu)
    assert pads["B1"].IsOnLayer(pcbnew.B_Cu) and pads["B1"].IsOnLayer(pcbnew.B_Mask)
    assert not any(p.IsOnLayer(pcbnew.F_Paste) or p.IsOnLayer(pcbnew.B_Paste) for p in pads.values())
    assert TO(pads["B12"].GetSize().y) == pytest.approx(2.4) and TO(pads["B11"].GetSize().y) == pytest.approx(4.0)
    assert TO(pads["A1"].GetPosition().y) == pytest.approx(-2.0)     # runs inward from the edge at y = 0
    with pytest.raises(ValueError):
        fpgen.Footprint("X").card_edge(["A1"], [])
