"""Router test boards for the KVM (tools/dsn_export.py): each board's pre-route state as a Specctra DSN with an
oxide-route constraints sidecar, the pre-route board, and the committed routing as a reference DSN, in
kvm/hardware/router/ (generated; README.md there lists them).

    $PY kvm/hardware/design/export_dsn.py [OUTDIR] [--board B ...]

* bridge, bridge-hop: the committed board without its unlocked copper (the GND stitching vias; the pairs are
  locked), zones kept unfilled (the VLINK arches and GND planes are pours). Reference: the committed board.
* base: no committed board yet, so it is generated: placement and pair routing (pcb_base.build without routing),
  then pcb_base.pre_route, exactly what Freerouting gets, with the same layer rule (Power on F.Cu / B.Cu) and the
  split-plane islands on In2. No reference until the base routes completely.
* module2, module4: no layout yet (listed, nothing exported).

GND stays in the DSN (oxide-route handles plane nets itself); the sidecar names In1 / In4 (and on the bridges In2 /
In3) as GND planes and carries the per-layer pair geometry (layout.PAIR_OUTER / PAIR_IN3)."""
import argparse
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
sys.path.insert(0, HERE)
import dsn_export  # noqa: E402
import layout as L  # noqa: E402

KICAD = os.path.join(HERE, "..", "kicad")
OUT = os.path.join(HERE, "..", "router")
BOARDS = ["bridge", "bridge-hop", "base", "module2", "module4"]
NOTES = {
    "bridge": "passive gold-finger bridge: every pair locked; the router's work is the GND stitching (vias to the "
              "planes) and VLINK across the arches",
    "bridge-hop": "the long loss-emulator bridge, as `bridge`",
    "base": "the full test: 36 locked pairs, ~287 connections, Power held to F.Cu / B.Cu, In2 split into supply "
            "islands (wire keep-outs off them). Not yet routed to completion by any router, so no reference",
    "module2": "no layout yet",
    "module4": "no layout yet",
}


def layer_rules():
    return {cls: {"F.Cu": L.PAIR_OUTER[cls], "B.Cu": L.PAIR_OUTER[cls], "In3.Cu": L.PAIR_IN3[cls]}
            for cls in L.PAIR_OUTER}


def export(board, outdir):
    out = os.path.join(outdir, board)
    if board in ("bridge", "bridge-hop"):
        return dsn_export.export(L.pcb_path(board, KICAD), out, pre_route=True,
                                 planes={f"In{i}.Cu": "GND" for i in range(1, 5)}, layer_rules=layer_rules())
    if board == "base":
        import pcb_base
        with tempfile.TemporaryDirectory() as stage:
            shutil.copytree(L.project_dir(board, KICAD), L.project_dir(board, stage))     # netlist, project
            pcb = pcb_base.build(board, stage, route=False)
            pcb_base.pre_route(board, pcb, lambda m: print(f"[{board}] {m}", flush=True))
            return dsn_export.export(pcb, out, layer_rules=layer_rules(),
                                     planes={x: "GND" for x in pcb_base.PLANES if x != pcb_base.SPLIT_LAYER},
                                     class_layers=pcb_base.CLASS_LAYERS, split_planes=pcb_base.split_planes())
    print(f"[{board}] no layout yet: skipped")
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("outdir", nargs="?", default=OUT)
    ap.add_argument("--board", action="append", choices=BOARDS)
    a = ap.parse_args(argv)
    outdir = os.path.abspath(a.outdir)
    entries = [(b, export(b, outdir), NOTES[b]) for b in a.board or BOARDS]
    if not a.board:
        dsn_export.write_index(outdir, "KVM", entries, "$PY kvm/hardware/design/export_dsn.py")


if __name__ == "__main__":
    main()
