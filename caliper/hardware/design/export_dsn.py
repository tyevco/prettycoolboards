"""Router test boards for the caliper (tools/dsn_export.py): each board's pre-route state as a Specctra DSN with an
oxide-route constraints sidecar, the pre-route board, and the committed routing as a reference DSN, in
caliper/hardware/router/ (generated; README.md there lists them).

    $PY caliper/hardware/design/export_dsn.py [OUTDIR] [--board slider|scale ...]

* slider: the committed board without its unlocked copper and without the post-route pours (only GND_PLANE on In1
  stays, unfilled; every rule area stays), as layout.generate(pours=False) leaves it for Freerouting. The CAP_EL_*
  electrode nets are dropped as route() drops them (their locked copper becomes keep-outs) and ROUTER_KEEPOUTS are
  added; GND stays in the DSN (the sidecar names In1 its plane). Reference: the committed board.
* scale: the committed board (it has no nets to route; a load test)."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
sys.path.insert(0, HERE)
import pcbnew  # noqa: E402

import dsn_export  # noqa: E402
import layout  # noqa: E402

OUT = os.path.join(HERE, "..", "router")
BOARDS = ["slider", "scale"]
NOTES = {
    "slider": "158 connections on 4 layers; the edge-band keepout is a polygon with a window; the CAP_EL electrode "
              "nets are dropped as keep-outs; USB_DP / USB_DM pair. Reference: Freerouting + finish_route",
    "scale": "no nets: a load test only",
}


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
    ap.add_argument("outdir", nargs="?", default=OUT)
    ap.add_argument("--board", action="append", choices=BOARDS)
    a = ap.parse_args(argv)
    outdir = os.path.abspath(a.outdir)
    entries = [(b, export(b, outdir), NOTES[b]) for b in a.board or BOARDS]
    if not a.board:
        dsn_export.write_index(outdir, "Caliper", entries, "$PY caliper/hardware/design/export_dsn.py")


if __name__ == "__main__":
    main()
