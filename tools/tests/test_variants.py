"""Assembly variants: the Variants field decides which parts a variant fits (BOM and a DNP board copy)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import fab  # noqa: E402
import pcbgen  # noqa: E402


def test_fitted():
    assert fab.fitted({}, "1H") and fab.fitted({}, None)
    assert fab.fitted({"Variants": "2H"}, "2H")
    assert not fab.fitted({"Variants": "2H"}, "1H")
    assert fab.fitted({"Variants": "2H, 4P"}, "4P")
    assert fab.fitted({"Variants": "2H"}, None)        # the full board fits everything


def test_variant_board(tmp_path):
    bb = pcbgen.BoardBuilder(copper_layers=2)
    bb.rules()
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (20, 0), (20, 20), (0, 20)])
    for ref, variants in (("U1", None), ("U2", "2H")):
        fp = pcbnew.FOOTPRINT(bb.board)
        fp.SetReference(ref)
        if variants:
            pcbgen.set_field_hidden(fp, "Variants", variants)
        bb.board.Add(fp)
    src = str(tmp_path / "m.kicad_pcb")
    bb.save(src, fill=False)
    out = str(tmp_path / "m-1H.kicad_pcb")
    assert fab.variant_board(src, out, "1H") == ["U2"]
    b = pcbnew.LoadBoard(out)
    dnp = {fp.GetReference(): fp.IsDNP() for fp in b.GetFootprints()}
    assert dnp == {"U1": False, "U2": True}
    out2 = str(tmp_path / "m-2H.kicad_pcb")
    assert fab.variant_board(src, out2, "2H") == []
