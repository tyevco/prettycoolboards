#!/usr/bin/env python3
"""Check the generated netlists against the capture contract in nets.py.

usage: python3 kvm/hardware/design/check_contract.py [--kicad DIR]

  * base: every nets.BASE_MCU_PINS entry is the net on that ESP32-S3-MINI-1 pin (unused pins unconnected).
  * module2 / module4: every nets.module_mcu_pins(ports) entry is the net on that STM32G0B1 pin (None = no net).
  * every board with a link connector: each slot / tab pad carries nets.link_net(function) (tools/link_contract.py
    checks the pairs across boards as well).
Exit code 1 on any mismatch.
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, HERE)

import sexpr  # noqa: E402

import nets  # noqa: E402

KICAD = os.path.join(HERE, "..", "kicad")


def _find(node, key):
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == key]


def _val(node, key):
    f = _find(node, key)
    return str(f[0][1]) if f else None


def load(path):
    """(ref, pin number) -> net, and (ref, pin name) -> net (names as the symbol has them)."""
    with open(path, encoding="utf-8") as f:
        tree = sexpr.parse(f.read())
    by_num, by_name = {}, {}
    for n in _find(_find(tree, "nets")[0], "net"):
        name = _val(n, "name")
        short = None if name.startswith("unconnected-") else name.rsplit("/", 1)[-1]
        for node in _find(n, "node"):
            ref, pin, func = _val(node, "ref"), _val(node, "pin"), _val(node, "pinfunction")
            if func and pin and func.endswith("_" + pin):
                func = func[:-len(pin) - 1]
            by_num[(ref, pin)] = short
            if func:
                by_name.setdefault((ref, func), set()).add(short)
    return by_num, by_name


def check_pins(errs, board, ref, expected, by_num, by_name, numbers=None):
    numbers = numbers or {}
    for pin, net in expected.items():
        key = numbers.get(pin)
        got = {by_num.get((ref, key))} if key else by_name.get((ref, pin), {None})
        if got != {net}:
            errs.append(f"{board}: {ref} pin {pin}: expected {net}, netlist has {sorted(map(str, got))}")


def check_link(errs, board, ref, by_num, down=False):
    for pad, fn in nets.LINK_PINS.items():
        want = nets.link_net(fn, down)
        got = by_num.get((ref, pad))
        if got != want:
            errs.append(f"{board}: {ref}.{pad} ({fn}): expected {want}, netlist has {got}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kicad", default=KICAD, help="directory holding <board>/prettycool-kvm-<board>.net")
    a = ap.parse_args()
    errs = []

    def net(board):
        return load(os.path.join(a.kicad, board, f"prettycool-kvm-{board}.net"))

    num, name = net("base")
    exp = dict(nets.BASE_MCU_PINS)
    exp.update({g: None for g in nets.BASE_MCU_UNUSED})
    check_pins(errs, "base", "U10", exp, num, name)
    check_link(errs, "base", "J90", num)

    for board, ports in nets.MODULE_PORTS.items():
        num, name = net(board)
        check_pins(errs, board, "U80", nets.module_mcu_pins(ports), num, name, nets.MODULE_MCU_PIN_NUMBER)
        check_link(errs, board, "J70", num)
        check_link(errs, board, "J71", num, down=True)

    for board in ("bridge", "bridge-hop"):
        num, name = net(board)
        check_link(errs, board, "J1", num)
        check_link(errs, board, "J2", num)

    for e in errs:
        print("CONTRACT:", e)
    print("contract:", "OK" if not errs else f"{len(errs)} mismatches")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
