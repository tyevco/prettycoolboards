"""freeroute: the DSN it hands Freerouting has the plane net taken out (no plane, no network entry, no class member,
its copper turned into keep-outs), a class restricted to its layers, the clearances widened and the extra
keep-outs; and with the jar installed, a tiny board routes end to end with its locked GND copper untouched."""

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

pcbnew = pytest.importorskip("pcbnew")
import freeroute  # noqa: E402
import pcbgen  # noqa: E402

R = "Resistor_SMD:R_0603_1608Metric"


def _board(path):
    bb = pcbgen.BoardBuilder(copper_layers=4)
    bb.rules(track=0.2, clearance=0.2, via=0.6, via_drill=0.3)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (30, 0), (30, 20), (0, 20)])
    b = bb.board
    nets = {}
    for n in ("SIG", "GND"):
        ni = pcbnew.NETINFO_ITEM(b, n)
        b.Add(ni)
        nets[n] = ni
    for ref, x in (("R1", 6), ("R2", 24)):
        fp = bb.load_footprint(R)
        fp.SetReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(10)))
        b.Add(fp)
        for pad in fp.Pads():
            pad.SetNet(nets["SIG" if pad.GetNumber() == "1" else "GND"])
    # a locked GND fan-out (track + via), as pcbgen.fanout_vias leaves it
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(6.8), pcbnew.FromMM(12)))
    v.SetWidth(pcbnew.FromMM(0.6))
    v.SetDrill(pcbnew.FromMM(0.3))
    v.SetNet(nets["GND"])
    v.SetLocked(True)
    b.Add(v)
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(6.8), pcbnew.FromMM(10)))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(6.8), pcbnew.FromMM(12)))
    t.SetWidth(pcbnew.FromMM(0.3))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNet(nets["GND"])
    t.SetLocked(True)
    b.Add(t)
    z = pcbnew.ZONE(b)
    z.SetLayer(pcbnew.In1_Cu)
    z.SetNet(nets["GND"])
    o = z.Outline()
    o.NewOutline()
    for x, y in ((0, 0), (30, 0), (30, 20), (0, 20)):
        o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    b.Add(z)
    pcbnew.SaveBoard(path, b)
    pcbgen.set_plane_layers(path, ["In1.Cu", "In2.Cu"])
    return path


def test_prepare_drops_plane_net(tmp_path):
    pcb = _board(str(tmp_path / "t.kicad_pcb"))
    raw = str(tmp_path / "raw.dsn")
    pcbgen.export_dsn(pcb, raw)
    s0 = open(raw).read()
    assert "(plane GND" in s0 or '(plane "GND"' in s0          # KiCad exports the In1 zone as GND's plane
    assert re.search(r"\(net GND\s", s0)
    # the class holding SIG (its name follows the process's net settings, which other tests change: look it up)
    cname = next(m.group(1) for m in re.finditer(r"\(class (\S+)([^(]*)", s0) if "SIG" in m.group(2))
    dsn = str(tmp_path / "t.dsn")
    freeroute.prepare(pcb, dsn, drop_nets=("GND",), margin_um=10,
                      keepouts=[("F.Cu", [(10, 5), (12, 5), (12, 7), (10, 7)])],
                      class_layers={cname: ["F.Cu", "B.Cu"]})
    s = open(dsn).read()
    assert "(plane GND" not in s and '(plane "GND"' not in s
    assert not re.search(r"\(net GND\s", s)
    assert re.search(r"\(net SIG\s", s)
    assert s.find(f"(class {cname}") >= 0
    cls = s[s.find(f"(class {cname}"):]
    assert " GND" not in cls[:cls.index("(circuit")]
    assert "(use_layer F.Cu B.Cu)" in s
    # the locked GND via and track are now keep-outs, on the signal layers only
    assert s.count('(keepout "" (circle') == 2                 # F.Cu and B.Cu (In1 / In2 are planes)
    assert '(keepout "" (path F.Cu' in s
    assert '(keepout "" (polygon F.Cu 0 10000.0 -5000.0' in s
    c0 = sorted({float(m) for m in re.findall(r"\(clearance ([0-9.]+)", s0)})
    c1 = sorted({float(m) for m in re.findall(r"\(clearance ([0-9.]+)", s)})
    assert c1 == [c + 10 for c in c0]


def test_prepare_assigns_project_classes(tmp_path):
    """KiCad's scripted DSN export puts every net in kicad_default; prepare() moves each net into its project class
    (the .kicad_pro's patterns), with that class's width and clearance, so use_layers has a class to act on."""
    import json
    pcb = _board(str(tmp_path / "t.kicad_pcb"))
    pro = str(tmp_path / "t.kicad_pro")
    d = json.load(open(pro)) if os.path.exists(pro) else {}
    ns = d.setdefault("net_settings", {})
    ns.setdefault("classes", []).append({"name": "Power", "track_width": 1.0, "clearance": 0.3,
                                         "via_diameter": 0.6, "via_drill": 0.3})
    ns["netclass_patterns"] = [{"netclass": "Power", "pattern": "S?G"}]
    json.dump(d, open(pro, "w"))
    dsn = str(tmp_path / "t.dsn")
    counts = freeroute.prepare(pcb, dsn, drop_nets=("GND",), margin_um=0, class_layers={"Power": ["F.Cu", "B.Cu"]})
    assert counts == {"Power": 1}
    s = open(dsn).read()
    m = re.search(r"\(class Power ([^(]*)", s)
    assert m and m.group(1).split() == ["SIG"]
    blk = s[m.start():pcbgen.sexpr_end(s, m.start())]
    assert "(width 1000)" in blk and "(clearance 300)" in blk and "(use_layer F.Cu B.Cu)" in blk
    assert "(use_via" in blk
    with pytest.raises(ValueError, match="no class 'Signal'"):
        freeroute.prepare(pcb, dsn, drop_nets=("GND",), class_layers={"Signal": ["F.Cu"]})


def test_complement_rects():
    """The box less a rectilinear island, as rectangles that cover exactly the rest; a slanted edge is refused."""
    rects = freeroute.complement_rects((0, 0, 10, 10), [[(2, 2), (6, 2), (6, 5), (2, 5)]])
    area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in rects)
    assert abs(area - (100 - 12)) < 1e-9
    assert not any(x0 < 4 < x1 and y0 < 3 < y1 for x0, y0, x1, y1 in rects)       # nothing over the island
    with pytest.raises(ValueError, match="not axis-parallel"):
        freeroute.complement_rects((0, 0, 10, 10), [[(2, 2), (6, 2), (4, 5)]])


def _split_board(path):
    """R1 / R2 pin 1 on SIG, pin 2 on +3V3; +3V3's only copper is an island on In2 under R1 (x 1..12)."""
    bb = pcbgen.BoardBuilder(copper_layers=4)
    bb.rules(track=0.2, clearance=0.2, via=0.6, via_drill=0.3)
    bb.polyline(pcbnew.Edge_Cuts, [(0, 0), (30, 0), (30, 20), (0, 20)])
    b = bb.board
    nets = {n: pcbnew.NETINFO_ITEM(b, n) for n in ("SIG", "+3V3")}
    for ni in nets.values():
        b.Add(ni)
    for ref, x in (("R1", 6), ("R2", 24)):
        fp = bb.load_footprint(R)
        fp.SetReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(10)))
        b.Add(fp)
        for pad in fp.Pads():
            pad.SetNet(nets["SIG" if pad.GetNumber() == "1" else "+3V3"])
    island = [(1, 1), (12, 1), (12, 19), (1, 19)]
    z = pcbnew.ZONE(b)
    z.SetLayer(pcbnew.In2_Cu)
    z.SetNet(nets["+3V3"])
    o = z.Outline()
    o.NewOutline()
    for x, y in island:
        o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    b.Add(z)
    pcbnew.SaveBoard(path, b)
    return island


def test_split_plane_refuses_a_power_layer(tmp_path):
    path = str(tmp_path / "s.kicad_pcb")
    island = _split_board(path)
    pcbgen.set_plane_layers(path, ["In1.Cu", "In2.Cu"])
    with pytest.raises(ValueError, match="power layer"):
        freeroute.prepare(path, str(tmp_path / "s.dsn"), drop_nets=(), split_planes={"In2.Cu": [island]})


@pytest.mark.skipif(not os.path.exists(freeroute.JAR), reason="Freerouting jar not installed")
def test_split_plane_island_is_reached_by_vias(tmp_path):
    """The split layer stays a signal layer: R1's +3V3 pin gets its via down to the island, R2's is joined to it,
    KiCad counts +3V3 connected once the island is filled, and nothing is routed on In2 outside the island (the
    wire keep-outs over the rest of the layer; that copper is GND under the pairs)."""
    path = str(tmp_path / "s.kicad_pcb")
    island = _split_board(path)
    pcbgen.set_plane_layers(path, ["In1.Cu"])
    dsn = str(tmp_path / "chk.dsn")
    freeroute.prepare(path, dsn, drop_nets=(), split_planes={"In2.Cu": [island]})
    assert "(wire_keepout" in open(dsn).read()
    assert freeroute.run(path, drop_nets=(), minutes=1, optimizer_passes=1, split_planes={"In2.Cu": [island]},
                         log=lambda m: None)
    b = pcbnew.LoadBoard(path)
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() == "+3V3"]
    assert vias, "no via down to the +3V3 island"
    assert not [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetLayer() == pcbnew.In2_Cu]
    import finish_route
    assert "+3V3" not in finish_route.unconnected_by_net(path)


@pytest.mark.skipif(not os.path.exists(freeroute.JAR), reason="Freerouting jar not installed")
def test_run_routes_and_keeps_locked_gnd(tmp_path):
    pcb = _board(str(tmp_path / "t.kicad_pcb"))
    assert freeroute.run(pcb, drop_nets=("GND",), minutes=1, optimizer_passes=1, log=lambda m: None)
    b = pcbnew.LoadBoard(pcb)
    sig = [t for t in b.GetTracks() if t.GetNetname() == "SIG"]
    assert sig, "SIG was not routed"
    gnd = [t for t in b.GetTracks() if t.GetNetname() == "GND"]
    assert len(gnd) == 2 and all(t.IsLocked() for t in gnd)      # only the fan-out: GND was not routed
    assert all(b.GetLayerName(t.GetLayer()) in ("F.Cu", "B.Cu") for t in sig if t.Type() == pcbnew.PCB_TRACE_T)


QUOTED_DSN = """(pcb x
  (structure
    (layer F.Cu (type signal))
    (layer B.Cu (type signal))
  )
  (network
    (net "CAP_EL_1 (experimental)"
      (pins U1-1 U1-2)
    )
    (net SIG
      (pins R1-1 R2-1)
    )
    (class kicad_default "" "CAP_EL_1 (experimental)" SIG "/Sheet A/LONG_NAME"
      (circuit
        (use_via Via[0-1]_600:300_um)
      )
      (rule (width 200) (clearance 200))
    )
  )
  (wiring
    (wire (path F.Cu 200  1000 -1000  2000 -1000  3000 -2000)(net "CAP_EL_1 (experimental)")
      (type fix))
    (via "Via[0-1]_600:300_um"  3000 -2000 (net "CAP_EL_1 (experimental)")(type fix))
    (wire (path F.Cu 200  5000 -1000  6000 -1000)(net SIG)(type fix))
  )
)
"""


def test_drop_net_quoted_name():
    """A net whose name needs quoting (spaces, parentheses) is dropped by its plain name: network entry, class
    member (the class list is read past the "(" inside the name), and its wire even where KiCad wrapped the entry
    onto a second line (no orphan "(type fix))" left behind). Its copper becomes keep-outs; other nets stay."""
    s = freeroute.drop_net(QUOTED_DSN, "CAP_EL_1 (experimental)")
    assert "CAP_EL_1" not in s
    assert s.count("(") == s.count(")")
    assert re.search(r'\(class kicad_default "" SIG "/Sheet A/LONG_NAME"\s+\(circuit', s)
    assert '(keepout "" (path F.Cu 200 1000 -1000 2000 -1000 3000 -2000))' in s
    assert s.count('(keepout "" (circle') == 2           # the via, on both signal layers
    assert "(net SIG)(type fix)" in s and "(net SIG\n" in s
    assert "(type fix))\n    (via" not in s and not re.search(r"^\s*\(type fix\)\)\s*$", s, re.M)
    assert freeroute.dsn_token("SIG") == "SIG" and freeroute.dsn_token("A B") == '"A B"'
