"""link_contract: one connector pinout checked on every board's netlist (renamed slots, no-connects, pairs)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import link_contract as lc  # noqa: E402


def _netlist(path, ref, pins):
    """A minimal KiCad netlist: part `ref` with {pin: net}."""
    nets = {}
    for pin, net in pins.items():
        nets.setdefault(net, []).append(pin)
    comp = (f'(comp (ref "{ref}") (value "SLOT") (footprint "x:y") '
            f'(sheetpath (names "/") (tstamps "/")) (tstamps "00000000-0000-0000-0000-000000000001"))')
    body = " ".join(f'(net (code "{i + 1}") (name "{n}") ' + " ".join(f'(node (ref "{ref}") (pin "{p}"))' for p in ps)
                    + ")" for i, (n, ps) in enumerate(nets.items()))
    with open(path, "w", encoding="utf-8") as f:
        f.write(f'(export (version "E") (components {comp}) (nets {body}))')
    return path


EXP = {"A1": "GND", "A2": "H1_D0_P", "A3": "H1_D0_N", "A4": "VLINK", "A5": "SDA"}


def test_matching_boards(tmp_path):
    up = _netlist(tmp_path / "up.net", "J1", EXP)
    dn = _netlist(tmp_path / "dn.net", "J2", {"A1": "GND", "A2": "/link/DN_H1_D0_P", "A3": "DN_H1_D0_N",
                                             "A4": "VLINK", "A5": "SDA"})
    errs = lc.check(EXP, [(str(up), "J1", ""), (str(dn), "J2", "DN_")], shared=("VLINK", "SDA"))
    assert errs == []


def test_swapped_pair_and_extra_pin(tmp_path):
    bad = dict(EXP, A2="H1_D0_N", A3="H1_D0_P", B9="CEC")
    n = _netlist(tmp_path / "bad.net", "J1", bad)
    errs = lc.check(EXP, [(str(n), "J1", "")])
    assert any("J1.A2: expected H1_D0_P, found H1_D0_N" in e for e in errs)
    assert any("J1.B9" in e for e in errs)


def test_no_connect(tmp_path):
    part = {k: v for k, v in EXP.items() if k != "A5"}
    n = _netlist(tmp_path / "nc.net", "J1", dict(part, A5="unconnected-(J1-A5)"))
    assert any("A5" in e for e in lc.check(EXP, [(str(n), "J1", "")]))
    assert lc.check(EXP, [(str(n), "J1", "")], allow_nc=("A5",)) == []


def test_pairs_adjacent():
    adj = lambda a, b: a[0] == b[0] and abs(int(a[1:]) - int(b[1:])) == 1  # noqa: E731
    assert lc.check_pairs(EXP, adj) == []
    errs = lc.check_pairs({"A2": "X_P", "A5": "X_N", "A7": "Y_N"}, adj)
    assert any("not adjacent" in e for e in errs) and any("Y_N has no Y_P" in e for e in errs)
    # an active-low signal named *_N is not a pair half once it is declared single-ended
    assert lc.check_pairs({"A2": "X_P", "A3": "X_N", "A7": "INT_N"}, adj, single_ended=["INT_N"]) == []
    assert lc.check_pairs({"A2": "X_P", "A3": "X_N", "A7": "INT_N"}, adj) == ["INT_N has no INT_P"]
