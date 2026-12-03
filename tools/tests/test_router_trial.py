"""router_trial: a router test board (dsn_export) routed by Freerouting, its session graded by KiCad (the routed
net closed, the plane net reported apart), result.json written with the DSN hash, and RESULTS.md marking a result
whose DSN has changed since as stale."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

pcbnew = pytest.importorskip("pcbnew")
import dsn_export  # noqa: E402
import router_trial  # noqa: E402
from test_dsn_export import _routed_board  # noqa: E402


@pytest.mark.skipif(not os.path.exists(router_trial.JAR), reason="Freerouting jar not installed")
def test_freerouting_trial_graded(tmp_path):
    pcb = _routed_board(str(tmp_path / "t.kicad_pcb"))
    rdir = str(tmp_path / "router")
    dsn_export.export(pcb, os.path.join(rdir, "t"), pre_route=True, keep_zones={"GND_PLANE"},
                      planes={"In1.Cu": "GND"}, log=lambda m: None)
    info = router_trial.trial(os.path.join(rdir, "t"), "freerouting", minutes=1, log=lambda m: None)
    g = info["grade"]
    assert g is not None and g["drc_errors"] == 0
    assert "D_N" not in g["open"] and g["unconnected_signal"] == 0     # the stripped D_N track is routed again
    assert g["added"]["tracks"] > 0
    res = json.load(open(os.path.join(rdir, "t", "results", "freerouting", "result.json")))
    assert res["dsn_sha256"] == info["dsn_sha256"] and os.path.exists(
        os.path.join(rdir, "t", "results", "freerouting", "t.ses"))
    router_trial.write_table(rdir)
    table = open(os.path.join(rdir, "RESULTS.md")).read()
    assert "| `t` | freerouting" in table and "stale" not in table
    with open(os.path.join(rdir, "t", "t.dsn"), "a") as f:
        f.write("\n")
    router_trial.write_table(rdir)
    assert "stale: DSN changed" in open(os.path.join(rdir, "RESULTS.md")).read()
