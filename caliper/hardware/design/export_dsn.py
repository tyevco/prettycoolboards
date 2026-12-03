"""Router hand-off for the caliper boards (tools/dsn_export.py): each board's pre-route state as a Specctra DSN with
an oxide-route constraints sidecar, for trying other autorouters on them.

    $PY caliper/hardware/design/export_dsn.py OUTDIR [--board slider|scale ...]

* slider: the committed board without its unlocked copper and without the post-route pours (only GND_PLANE on In1
  stays, unfilled; every rule area stays), as layout.generate(pours=False) leaves it for Freerouting. The CAP_EL_*
  electrode nets are dropped as route() drops them (their locked copper becomes keep-outs) and ROUTER_KEEPOUTS are
  added; GND stays in the DSN (the sidecar names In1 its plane).
* scale: the committed board as it is (it has no nets to route; exported for completeness)."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
sys.path.insert(0, HERE)
import pcbnew  # noqa: E402

import dsn_export  # noqa: E402
import layout  # noqa: E402

BOARDS = ["slider", "scale"]


def export(board, outdir):
    pcb = layout.pcb_path(board)
    out = os.path.join(outdir, board)
    if board == "slider":
        el = tuple(str(n) for n in pcbnew.LoadBoard(pcb).GetNetsByName().keys() if "CAP_EL_" in str(n))
        keep = [(lay, layout.poly_page(layout.keepout_pts(shape))) for lay, shape in layout.ROUTER_KEEPOUTS]
        return dsn_export.export(pcb, out, pre_route=True, keep_zones={"GND_PLANE"}, drop_nets=el,
                                 planes={"In1.Cu": "GND"}, keepouts=keep)
    return dsn_export.export(pcb, out, pre_route=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("outdir")
    ap.add_argument("--board", action="append", choices=BOARDS)
    a = ap.parse_args(argv)
    for board in a.board or BOARDS:
        export(board, os.path.abspath(a.outdir))


if __name__ == "__main__":
    main()
