"""drugen: the generated .kicad_dru parses in KiCad and its pair rules fire in kicad-cli's DRC."""

import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import drugen  # noqa: E402


def test_text_shapes():
    r = drugen.pair("HDMI", "H1_*", gap=(0.14, 0.15, 0.16), uncoupled_max=3, skew_max=0.1)
    assert "A.inDiffPair('H1_*')" in r
    assert "(constraint diff_pair_gap (min 0.14mm) (opt 0.15mm) (max 0.16mm))" in r
    assert "(constraint skew (max 0.1mm) (within_diff_pairs))" in r
    m = drugen.matched("lanes", ["A_P", "A_N"], 1.0)
    assert "A.NetName == 'A_P' || A.NetName == 'A_N'" in m
    t = drugen.text([r, m])
    assert t.startswith("(version 1)\n") and t.count("(rule ") == 2
    with pytest.raises(ValueError):
        drugen.rule("empty", "A.NetName == 'X'")
    with pytest.raises(ValueError):
        drugen.length("x", ["N"])


pcbnew = pytest.importorskip("pcbnew")
import pcbgen  # noqa: E402

MM = pcbnew.FromMM


def _board(tmp_path, n_len):
    """A_P 20 mm and A_N `n_len` mm, side by side at 0.27 mm pitch (0.12 track, 0.15 gap)."""
    bb = pcbgen.BoardBuilder(copper_layers=4)
    bb.rules()
    bb.polyline(pcbnew.Edge_Cuts, [(-5, -5), (40, -5), (40, 10), (-5, 10)])
    b = bb.board
    for name, y, ln in (("A_P", 0.0, 20.0), ("A_N", 0.27, n_len)):
        net = pcbnew.NETINFO_ITEM(b, name)
        b.Add(net)
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I(MM(0), MM(y)))
        t.SetEnd(pcbnew.VECTOR2I(MM(ln), MM(y)))
        t.SetWidth(MM(0.12))
        t.SetLayer(pcbnew.F_Cu)
        t.SetNet(net)
        b.Add(t)
    path = str(tmp_path / "pair.kicad_pcb")
    bb.save(path, fill=False)
    return path


def _drc_types(path):
    rpt = path.replace(".kicad_pcb", "-drc.json")
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "-o", rpt, path],
                   capture_output=True, text=True, check=False)
    with open(rpt, encoding="utf-8") as f:
        d = json.load(f)
    return [v["type"] for v in d.get("violations", [])]


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_skew_rule_fires_in_kicad(tmp_path):
    rules = [drugen.pair("A", "A_*", skew_max=0.5)]
    long_n = _board(tmp_path, 25.0)
    drugen.write(long_n.replace(".kicad_pcb", ".kicad_dru"), rules)
    assert "skew_out_of_range" in _drc_types(long_n)

    sub = tmp_path / "ok"
    sub.mkdir()
    even = _board(sub, 20.0)
    drugen.write(even.replace(".kicad_pcb", ".kicad_dru"), rules)
    assert "skew_out_of_range" not in _drc_types(even)


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_layer_keyword_keeps_the_file_alive(tmp_path):
    """A quoted "outer" made KiCad drop the whole rule file without a word: the skew rule beside it must still fire."""
    assert "(layer outer)" in drugen.rule("o", "A.NetName == 'A_P'", "(constraint track_width (min 0.1mm))",
                                          layer="outer")
    assert '(layer "In3.Cu")' in drugen.rule("i", "A.NetName == 'A_P'", "(constraint track_width (min 0.1mm))",
                                             layer="In3.Cu")
    path = _board(tmp_path, 25.0)
    rules = [drugen.pair("A", "A_*", skew_max=0.5),
             drugen.rule("outer width", "A.NetName == 'A_P'", "(constraint track_width (min 0.05mm))", layer="outer")]
    drugen.write(path.replace(".kicad_pcb", ".kicad_dru"), rules)
    assert "skew_out_of_range" in _drc_types(path)


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_length_rule_fires_in_kicad(tmp_path):
    path = _board(tmp_path, 20.0)
    drugen.write(path.replace(".kicad_pcb", ".kicad_dru"), [drugen.length("A", ["A_P", "A_N"], lo=30, hi=40)])
    assert "length_out_of_range" in _drc_types(path)
