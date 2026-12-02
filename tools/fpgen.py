"""Generate simple footprints for parts missing from the KiCad libraries.

Example:
    fp = Footprint("PKMCS0909E", "Murata 9x9 mm piezo transducer, 2 SMD pads")
    fp.smd("1", -3.6, 0, 1.6, 2.0)
    fp.smd("2", 3.6, 0, 1.6, 2.0)
    fp.courtyard_rect(-4.75, -4.75, 4.75, 4.75)
    fp.fab_rect(-4.5, -4.5, 4.5, 4.5)
    fp.silk_rect(-4.6, -4.6, 4.6, 4.6)
    fp.save(LIB_DIR)   # LIB_DIR = .../dial_spinner.pretty
"""

from __future__ import annotations

import os

import pcbnew

MM = pcbnew.FromMM


def _v(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


class Footprint:
    def __init__(self, name: str, descr: str = "", tags: str = "", smd: bool = True):
        self.fp = pcbnew.FOOTPRINT(None)
        self.fp.SetFPIDAsString(name)
        self.name = name
        self.fp.SetLibDescription(descr)
        self.fp.SetKeywords(tags)
        self.fp.SetAttributes(pcbnew.FP_SMD if smd else pcbnew.FP_THROUGH_HOLE)
        ref = self.fp.Reference()
        ref.SetLayer(pcbnew.F_SilkS)
        val = self.fp.Value()
        val.SetLayer(pcbnew.F_Fab)

    def _pad(self, num, x, y, w, h, shape, attrib, layers, drill=None, rot=0.0, rr=0.25):
        p = pcbnew.PAD(self.fp)
        p.SetNumber(str(num))
        p.SetAttribute(attrib)
        p.SetShape(pcbnew.PAD_SHAPE_ROUNDRECT if shape == "roundrect" else
                   pcbnew.PAD_SHAPE_CIRCLE if shape == "circle" else
                   pcbnew.PAD_SHAPE_OVAL if shape == "oval" else pcbnew.PAD_SHAPE_RECT)
        if shape == "roundrect":
            p.SetRoundRectRadiusRatio(rr)
        p.SetSize(_v(w, h))
        if drill:
            p.SetDrillSize(_v(drill, drill) if not isinstance(drill, tuple) else _v(*drill))
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(l)
        p.SetLayerSet(ls)
        p.SetPosition(_v(x, y))
        p.SetFPRelativePosition(_v(x, y))
        p.SetOrientationDegrees(rot)
        self.fp.Add(p)
        return p

    def smd(self, num, x, y, w, h, shape="roundrect", rot=0.0, paste=True, layer="F"):
        cu, mask, pst = (pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste) if layer == "F" else \
            (pcbnew.B_Cu, pcbnew.B_Mask, pcbnew.B_Paste)
        layers = [cu, mask] + ([pst] if paste else [])
        return self._pad(num, x, y, w, h, shape, pcbnew.PAD_ATTRIB_SMD, layers, rot=rot)

    def tht(self, num, x, y, size, drill, shape="circle"):
        self.fp.SetAttributes(pcbnew.FP_THROUGH_HOLE)
        layers = [pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.F_Mask, pcbnew.B_Mask]
        p = self._pad(num, x, y, size, size, shape, pcbnew.PAD_ATTRIB_PTH, layers, drill=drill)
        ls = pcbnew.LSET.AllCuMask()
        ls.AddLayer(pcbnew.F_Mask)
        ls.AddLayer(pcbnew.B_Mask)
        p.SetLayerSet(ls)
        return p

    def exposed_pad(self, num, x, y, w, h, paste_grid=(2, 2), paste_ratio=0.5, via_grid=None, via_pitch=1.0,
                    via_drill=0.3, via_size=0.5, layer="F"):
        """A QFN/DFN thermal pad: copper and mask without paste, `paste_grid` (cols, rows) paste windows covering
        about `paste_ratio` of the pad (the usual 50-60 % so the part does not float), and an optional `via_grid`
        (cols, rows) of tented thermal vias at `via_pitch`, all numbered `num` so they join the pad's net."""
        cu, mask, pst = (pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste) if layer == "F" else \
            (pcbnew.B_Cu, pcbnew.B_Mask, pcbnew.B_Paste)
        pad = self._pad(num, x, y, w, h, "rect", pcbnew.PAD_ATTRIB_SMD, [cu, mask])
        cols, rows = paste_grid
        k = paste_ratio ** 0.5                       # each window's side scales by sqrt(area ratio)
        cw, ch = w / cols, h / rows
        for i in range(cols):
            for j in range(rows):
                cx = x - w / 2 + cw * (i + 0.5)
                cy = y - h / 2 + ch * (j + 0.5)
                self._pad("", cx, cy, cw * k, ch * k, "roundrect", pcbnew.PAD_ATTRIB_SMD, [pst])
        if via_grid:
            vc, vr = via_grid
            for i in range(vc):
                for j in range(vr):
                    vx = x + (i - (vc - 1) / 2) * via_pitch
                    vy = y + (j - (vr - 1) / 2) * via_pitch
                    v = self._pad(num, vx, vy, via_size, via_size, "circle", pcbnew.PAD_ATTRIB_PTH, [cu],
                                  drill=via_drill)
                    v.SetLayerSet(pcbnew.LSET.AllCuMask())          # tented: no mask opening, no paste
        return pad

    def card_edge(self, side_a, side_b, pitch=1.0, finger_w=0.7, finger_h=4.0, short=(), short_h=2.4,
                  edge_y=0.0, x0=0.0, key_after=None, key_gap=0.0):
        """Gold fingers along a board edge at y = `edge_y` (the fingers run from the edge inward, toward -y): pad
        names `side_a` on F.Cu and `side_b` on B.Cu, position by position, `pitch` apart from x = `x0`. A key
        notch after position `key_after` (1-based) adds `key_gap` mm; the notch itself is cut in the board
        outline. Names in `short` get `short_h` fingers (a PCIe-style presence pin mates last). No paste; the
        mask opens over the fingers. Returns the x of each position."""
        if len(side_a) != len(side_b):
            raise ValueError("side A and side B need the same number of positions (use '' for an empty one)")
        xs = []
        for i, (a, b) in enumerate(zip(side_a, side_b)):
            x = x0 + i * pitch + (key_gap if key_after is not None and i >= key_after else 0.0)
            xs.append(x)
            for name, cu, mask in ((a, pcbnew.F_Cu, pcbnew.F_Mask), (b, pcbnew.B_Cu, pcbnew.B_Mask)):
                if not name:
                    continue
                hgt = short_h if name in short else finger_h
                self._pad(name, x, edge_y - hgt / 2, finger_w, hgt, "rect", pcbnew.PAD_ATTRIB_SMD, [cu, mask])
        self.fp.SetAttributes(pcbnew.FP_SMD | pcbnew.FP_BOARD_ONLY)
        return xs

    def npth(self, x, y, drill):
        layers = [pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.F_Mask, pcbnew.B_Mask]
        return self._pad("", x, y, drill, drill, "circle", pcbnew.PAD_ATTRIB_NPTH, layers, drill=drill)

    def _rect(self, layer, x0, y0, x1, y1, width):
        s = pcbnew.PCB_SHAPE(self.fp)
        s.SetShape(pcbnew.SHAPE_T_RECT)
        s.SetStart(_v(x0, y0))
        s.SetEnd(_v(x1, y1))
        s.SetLayer(layer)
        s.SetWidth(MM(width))
        self.fp.Add(s)

    def line(self, layer, x0, y0, x1, y1, width=0.12):
        s = pcbnew.PCB_SHAPE(self.fp)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(_v(x0, y0))
        s.SetEnd(_v(x1, y1))
        s.SetLayer(layer)
        s.SetWidth(MM(width))
        self.fp.Add(s)

    def circle(self, layer, cx, cy, r, width=0.12):
        s = pcbnew.PCB_SHAPE(self.fp)
        s.SetShape(pcbnew.SHAPE_T_CIRCLE)
        s.SetCenter(_v(cx, cy))
        s.SetEnd(_v(cx + r, cy))
        s.SetLayer(layer)
        s.SetWidth(MM(width))
        self.fp.Add(s)

    def courtyard_rect(self, x0, y0, x1, y1):
        self._rect(pcbnew.F_CrtYd, x0, y0, x1, y1, 0.05)

    def fab_rect(self, x0, y0, x1, y1):
        self._rect(pcbnew.F_Fab, x0, y0, x1, y1, 0.1)

    def silk_rect(self, x0, y0, x1, y1):
        self._rect(pcbnew.F_SilkS, x0, y0, x1, y1, 0.12)

    def pin1_dot(self, x, y):
        self.circle(pcbnew.F_SilkS, x, y, 0.15, 0.3)

    def save(self, lib_dir):
        io = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP)   # KiCad 10 renamed it (9: PluginFind)
        if not os.path.isdir(lib_dir):
            os.makedirs(lib_dir)
        ref = self.fp.Reference()
        bb = self.fp.GetBoundingBox(False)
        ref.SetPosition(pcbnew.VECTOR2I(0, bb.GetTop() - MM(1.0)))
        self.fp.Value().SetPosition(pcbnew.VECTOR2I(0, bb.GetBottom() + MM(1.0)))
        io.FootprintSave(lib_dir, self.fp)
        return os.path.join(lib_dir, self.name + ".kicad_mod")
