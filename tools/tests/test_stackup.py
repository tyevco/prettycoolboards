"""N-layer boards: copper layer lists, the stack-up writer, plane layers, differential-pair net classes and the
grid router's default layers (4-layer defaults unchanged, 6-layer boards supported)."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import finish_route  # noqa: E402
import pcbgen  # noqa: E402

MM = pcbnew.FromMM

SIX = [  # a 6-layer stack for the test (thicknesses add up to 1.6 mm)
    ("F.Mask", "Top Solder Mask", 0.015, None, 3.8),
    ("F.Cu", "copper", 0.035, None, None),
    ("dielectric 1", "prepreg", 0.1, "2116", 4.1),
    ("In1.Cu", "copper", 0.0175, None, None),
    ("dielectric 2", "core", 0.5, "FR4", 4.6),
    ("In2.Cu", "copper", 0.0175, None, None),
    ("dielectric 3", "prepreg", 0.23, "2116", 4.1),
    ("In3.Cu", "copper", 0.0175, None, None),
    ("dielectric 4", "core", 0.5, "FR4", 4.6),
    ("In4.Cu", "copper", 0.0175, None, None),
    ("dielectric 5", "prepreg", 0.1, "2116", 4.1),
    ("B.Cu", "copper", 0.035, None, None),
    ("B.Mask", "Bottom Solder Mask", 0.015, None, 3.8),
]


def test_cu_layer_names():
    assert pcbgen.cu_layer_names(2) == ["F.Cu", "B.Cu"]
    assert pcbgen.cu_layer_names(4) == ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    assert pcbgen.cu_layer_names(6) == ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"]
    with pytest.raises(ValueError):
        pcbgen.cu_layer_names(1)


@pytest.mark.parametrize("n", [2, 4, 6])
def test_copper_layers_follow_the_board(n):
    b = pcbgen.BoardBuilder(copper_layers=n).board
    ids = pcbgen.copper_layers(b)
    assert [b.GetLayerName(i) for i in ids] == pcbgen.cu_layer_names(n)
    assert ids[0] == pcbnew.F_Cu and ids[-1] == pcbnew.B_Cu


def test_router_defaults_4_layer_unchanged():
    b = pcbgen.BoardBuilder(copper_layers=4).board
    r = finish_route.Router(b, log=lambda m: None)
    assert r.layers == [pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
    assert list(r.plane_layers) == [pcbnew.In1_Cu]
    assert r.via_layers == [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]


def test_router_defaults_6_layer():
    b = pcbgen.BoardBuilder(copper_layers=6).board
    r = finish_route.Router(b, log=lambda m: None)
    assert len(r.via_layers) == 6
    assert pcbnew.In1_Cu not in r.layers and len(r.layers) == 5
    r2 = finish_route.Router(b, layers=[pcbnew.F_Cu, pcbnew.B_Cu], plane_layers=(pcbnew.In1_Cu, pcbnew.In4_Cu),
                             log=lambda m: None)
    assert r2.layers == [pcbnew.F_Cu, pcbnew.B_Cu]


def _saved_board(tmp_path, n):
    bb = pcbgen.BoardBuilder(copper_layers=n)
    bb.rules()
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (30, 0), (30, 20), (0, 20)])
    path = str(tmp_path / f"b{n}.kicad_pcb")
    bb.save(path, fill=False)
    return path


def test_apply_stackup_6_layer(tmp_path):
    path = _saved_board(tmp_path, 6)
    total = pcbgen.apply_stackup(path, SIX)
    assert total == pytest.approx(1.6, abs=1e-6)
    b = pcbnew.LoadBoard(path)
    assert b.GetCopperLayerCount() == 6
    assert pcbnew.ToMM(b.GetDesignSettings().GetBoardThickness()) == pytest.approx(1.6, abs=1e-6)
    s = open(path, encoding="utf-8").read()
    assert s.count('(type "copper")') == 6 and '(layer "In4.Cu"' in s
    again = pcbgen.apply_stackup(path, SIX)               # replacing a stack leaves one stack
    assert again == total and open(path, encoding="utf-8").read().count("(stackup") == 1


def test_apply_stackup_refuses_wrong_copper(tmp_path):
    path = _saved_board(tmp_path, 4)
    with pytest.raises(ValueError):
        pcbgen.apply_stackup(path, SIX)


def test_set_plane_layers(tmp_path):
    path = _saved_board(tmp_path, 6)
    pcbgen.set_plane_layers(path, ["In1.Cu", "In4.Cu"])
    s = open(path, encoding="utf-8").read()
    assert '"In1.Cu" power' in s and '"In4.Cu" power' in s and '"In2.Cu" signal' in s
    pcbgen.set_plane_layers(path, ["In1.Cu"])             # already a plane: fine
    with pytest.raises(RuntimeError):
        pcbgen.set_plane_layers(path, ["In9.Cu"])


def test_diff_pair_netclass(tmp_path):
    bb = pcbgen.BoardBuilder(copper_layers=6)
    bb.rules()
    bb.netclass("HDMI", ["H1_D0_P", "H1_D0_N"], track=0.12, clearance=0.2, via=0.45, via_drill=0.25,
                dp_width=0.12, dp_gap=0.15, dp_via_gap=0.3)
    nc = bb.board.GetDesignSettings().m_NetSettings.GetNetClassByName("HDMI")
    assert pcbnew.ToMM(nc.GetDiffPairWidth()) == pytest.approx(0.12)
    assert pcbnew.ToMM(nc.GetDiffPairGap()) == pytest.approx(0.15)
    assert pcbnew.ToMM(nc.GetDiffPairViaGap()) == pytest.approx(0.3)

    pro = tmp_path / "p.kicad_pro"
    pro.write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "track_width": 0.2}]}}))
    pcbgen.write_project_netclasses(str(pro), [
        ("HDMI", ["H1_D0_P", "H1_D0_N"], 0.12, 0.2, 0.45, 0.25, (0.12, 0.15, 0.3)),
        ("Power", ["VLINK"], 0.5, 0.2, 0.6, 0.3, None),
    ])
    d = json.loads(pro.read_text())
    cls = {c["name"]: c for c in d["net_settings"]["classes"]}
    assert cls["HDMI"]["diff_pair_width"] == 0.12 and cls["HDMI"]["diff_pair_gap"] == 0.15
    assert cls["HDMI"]["diff_pair_via_gap"] == 0.3
    assert "diff_pair_width" not in cls["Power"]
    pats = {(p["netclass"], p["pattern"]) for p in d["net_settings"]["netclass_patterns"]}
    assert pats == {("HDMI", "H1_D0_N"), ("HDMI", "H1_D0_P"), ("Power", "VLINK")}
