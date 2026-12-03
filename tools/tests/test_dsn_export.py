"""dsn_export: a routed board stripped back to its pre-route state (unlocked copper and pours gone, locked copper,
kept zones and rule areas stay), its DSN, and the oxide-route sidecar: stack-up with planes, project classes, a pair
gap only on classes that hold a pair, and the pairs found by name."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import dsn_export  # noqa: E402
import pcbgen  # noqa: E402

R = "Resistor_SMD:R_0603_1608Metric"
MM = pcbnew.FromMM


def _track(b, net, a, c, locked):
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(MM(a[0]), MM(a[1])))
    t.SetEnd(pcbnew.VECTOR2I(MM(c[0]), MM(c[1])))
    t.SetWidth(MM(0.2))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNet(net)
    t.SetLocked(locked)
    b.Add(t)


def _zone(b, net, layer, name):
    z = pcbnew.ZONE(b)
    z.SetLayer(layer)
    z.SetNet(net)
    z.SetZoneName(name)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((0, 0), (30, 0), (30, 20), (0, 20)):
        o.Append(MM(x), MM(y))
    b.Add(z)


def _routed_board(path):
    """Two resistors on pair nets D_P / D_N (class USB, from the project's patterns) and GND: D_P routed by a locked
    track (a pre-route), D_N by an unlocked one (the autorouter's), a GND plane on In1 and a GND pour on B.Cu."""
    bb = pcbgen.BoardBuilder(copper_layers=4)
    bb.rules(track=0.2, clearance=0.2, via=0.6, via_drill=0.3)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (30, 0), (30, 20), (0, 20)])
    b = bb.board
    nets = {}
    for n in ("D_P", "D_N", "GND"):
        nets[n] = pcbnew.NETINFO_ITEM(b, n)
        b.Add(nets[n])
    for ref, x, y, pins in (("R1", 6, 8, ("D_P", "GND")), ("R2", 24, 8, ("D_P", "GND")),
                            ("R3", 6, 12, ("D_N", "GND")), ("R4", 24, 12, ("D_N", "GND"))):
        fp = bb.load_footprint(R)
        fp.SetReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        b.Add(fp)
        for pad in fp.Pads():
            pad.SetNet(nets[pins[0] if pad.GetNumber() == "1" else pins[1]])
    # pin 1 to pin 1, around the resistors (a straight run would cross R1's GND pad)
    for a, c in (((5.2, 8), (5.2, 5)), ((5.2, 5), (23.2, 5)), ((23.2, 5), (23.2, 8))):
        _track(b, nets["D_P"], a, c, locked=True)
    for a, c in (((5.2, 12), (5.2, 15)), ((5.2, 15), (23.2, 15)), ((23.2, 15), (23.2, 12))):
        _track(b, nets["D_N"], a, c, locked=False)
    _zone(b, nets["GND"], pcbnew.In1_Cu, "GND_PLANE")
    _zone(b, nets["GND"], pcbnew.B_Cu, "GND_POUR")
    pcbnew.SaveBoard(path, b)
    pro = os.path.splitext(path)[0] + ".kicad_pro"
    d = json.load(open(pro)) if os.path.exists(pro) else {}
    ns = d.setdefault("net_settings", {})
    ns.setdefault("classes", [])
    ns["classes"] = [c for c in ns["classes"] if c.get("name") == "Default"] or [
        {"name": "Default", "track_width": 0.2, "clearance": 0.2, "diff_pair_gap": 0.25}]
    ns["classes"] += [{"name": "USB", "track_width": 0.2, "clearance": 0.2, "diff_pair_gap": 0.16},
                      {"name": "Power", "track_width": 0.5, "clearance": 0.2, "diff_pair_gap": 0.25}]
    ns["netclass_patterns"] = [{"netclass": "USB", "pattern": "D_?"}]
    json.dump(d, open(pro, "w"))
    return path


def test_find_pairs():
    nets = ["A_P", "A_N", "USB_DP", "USB_DM", "X_DP", "X_DN", "V+", "V-", "LONE_P", "B_N"]
    assert dsn_export.find_pairs(nets) == [("A_P", "A_N"), ("USB_DP", "USB_DM"), ("V+", "V-"), ("X_DP", "X_DN")]


def test_export_preroute_and_sidecar(tmp_path):
    """The pre-route copy keeps the locked track and the GND_PLANE zone, loses the unlocked track and the pour; the
    DSN keeps GND (no drop) and lists the locked wire as fixed; the sidecar has In1 as the GND plane, a pair gap on
    USB only (not on Power or the default class, which KiCad gives one too) and D_P / D_N as an explicit pair. Also
    writes the routed board's DSN as the reference routing. Also
    exercises the strip-then-export sequence in one process (BOARD.Remove there made the next LoadBoard fail)."""
    pcb = _routed_board(str(tmp_path / "t.kicad_pcb"))
    out = str(tmp_path / "out")
    res = dsn_export.export(pcb, out, pre_route=True, keep_zones={"GND_PLANE"}, planes={"In1.Cu": "GND"},
                            log=lambda m: None)
    dsn = res["dsn"]
    # the reference DSN is the routed board: it still has the autorouter's D_N wire
    assert "(net D_N)" in open(res["reference"]).read().split("(wiring")[1]
    pre = pcbnew.LoadBoard(os.path.join(out, "t-preroute.kicad_pcb"))
    tracks = list(pre.GetTracks())
    assert {t.GetNetname() for t in tracks} == {"D_P"} and all(t.IsLocked() for t in tracks)
    assert [z.GetZoneName() for z in pre.Zones()] == ["GND_PLANE"]
    s = open(dsn).read()
    assert "(net GND" in s and "(net D_N)" not in s.split("(wiring")[1]
    toml = open(os.path.join(out, "t.constraints.toml")).read()
    assert 'name = "In1.Cu"\ntype = "plane"\nnet = "GND"' in toml
    blocks = {b.split("]", 1)[0]: b for b in toml.split("[net_classes.")[1:]}
    assert "diff_pair_gap_nm = 160000" in blocks['"USB"']
    assert "diff_pair_gap" not in blocks['"Power"'] and "diff_pair_gap" not in blocks['"kicad_default"']
    assert '[[diff_pairs]]\nname = "D_P"\np_net = "D_P"\nn_net = "D_N"\nnet_class = "USB"' in toml
