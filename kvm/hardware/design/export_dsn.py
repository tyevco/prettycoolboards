"""Router hand-off for the KVM boards (tools/dsn_export.py): each board's pre-route state as a Specctra DSN with an
oxide-route constraints sidecar, for trying other autorouters on them.

    $PY kvm/hardware/design/export_dsn.py OUTDIR [--board B ...]

* bridge, bridge-hop: the committed board without its unlocked copper (the GND stitching vias; the pairs are
  locked), zones kept unfilled (the VLINK arches and GND planes are pours).
* base: no committed board yet, so it is generated: placement and pair routing (pcb_base.build without routing),
  then pcb_base.pre_route, exactly what Freerouting gets, with the same layer rule (Power on F.Cu / B.Cu) and the
  split-plane islands on In2.
* module2, module4: no layout yet (skipped).

GND stays in the DSN (oxide-route handles plane nets itself); the sidecar names In1 / In4 (and on the bridges In2 /
In3) as GND planes and carries the per-layer pair geometry (layout.PAIR_OUTER / PAIR_IN3)."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
sys.path.insert(0, HERE)
import dsn_export  # noqa: E402
import layout as L  # noqa: E402

KICAD = os.path.join(HERE, "..", "kicad")
BOARDS = ["bridge", "bridge-hop", "base", "module2", "module4"]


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
        import shutil
        stage = os.path.join(out, "stage")
        shutil.rmtree(stage, ignore_errors=True)
        shutil.copytree(L.project_dir(board, KICAD), L.project_dir(board, stage))     # netlist, project
        pcb = pcb_base.build(board, stage, route=False)
        pcb_base.pre_route(board, pcb, lambda m: print(f"[{board}] {m}", flush=True))
        return dsn_export.export(pcb, out, planes={x: "GND" for x in pcb_base.PLANES if x != pcb_base.SPLIT_LAYER},
                                 layer_rules=layer_rules(), class_layers=pcb_base.CLASS_LAYERS,
                                 split_planes=pcb_base.split_planes())
    print(f"[{board}] no layout yet: skipped")
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("outdir")
    ap.add_argument("--board", action="append", choices=BOARDS)
    a = ap.parse_args(argv)
    for board in a.board or BOARDS:
        export(board, os.path.abspath(a.outdir))


if __name__ == "__main__":
    main()
