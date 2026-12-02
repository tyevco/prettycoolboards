"""Cross-board connector contract: the same pin carries the same signal on every board of a system.

A system of boards that plug together (the KVM's base, modules and bridges) has one connector pinout, written once
(`expected`: pin -> net). Each board's netlist must put exactly those nets on the pins of each of its connector
instances. An instance may rename the nets (a module's downstream slot carries the next hop's signals: prefix
"DN_"), and may skip pins the board leaves unconnected (`allow_nc`). Differential pairs stay pairs because the
expected map names both nets; check_pairs() also checks that the map puts every _P next to its _N.

    errs = link_contract.check(LINK_PINS, [("kvm/hardware/kicad/base/x.net", "J10", ""),
                                           ("kvm/hardware/kicad/module2/y.net", "J20", ""),
                                           ("kvm/hardware/kicad/module2/y.net", "J21", "DN_")])

A net name is compared without its sheet path ("/link/H1_D0_P" -> "H1_D0_P"). An unconnected pin's net in a KiCad
netlist is "unconnected-(...)" or absent; both count as no-connect.
"""

from __future__ import annotations

import re
import sys

import pcbgen


def _short(net):
    return net.rsplit("/", 1)[-1]


def pin_nets(netlist, ref):
    """{pin: net} for part `ref` in `netlist` (no-connect pins left out)."""
    _, nets = pcbgen.load_netlist(netlist)
    out = {}
    for name, nodes in nets.items():
        if name.startswith("unconnected-") or name.startswith("Net-("):
            continue
        for r, pin in nodes:
            if r == ref:
                out[pin] = _short(name)
    return out


def _want(net, prefix, shared):
    """The net a renamed instance should carry: GND, '+' rails and `shared` nets (power, a shared bus) are the same
    on every slot of a board; the rest take the prefix."""
    if not prefix or net == "GND" or net.startswith("+") or net in shared:
        return net
    return prefix + net


def check(expected, instances, allow_nc=(), shared=()):
    """Errors (strings) for every instance whose pins disagree with `expected` {pin: net}.
    `instances`: (netlist path, ref, prefix); `shared`: nets a prefix leaves alone (besides GND and '+' rails)."""
    errs = []
    for netlist, ref, prefix in instances:
        try:
            have = pin_nets(netlist, ref)
        except FileNotFoundError:
            errs.append(f"{netlist}: no netlist")
            continue
        if not have:
            errs.append(f"{netlist}: {ref} not found or has no connected pins")
            continue
        for pin, net in expected.items():
            want = _want(net, prefix, shared)
            got = have.get(pin)
            if got is None:
                if pin not in allow_nc:
                    errs.append(f"{netlist} {ref}.{pin}: expected {want}, not connected")
            elif got != want:
                errs.append(f"{netlist} {ref}.{pin}: expected {want}, found {got}")
        for pin, got in sorted(have.items()):
            if pin not in expected:
                errs.append(f"{netlist} {ref}.{pin}: {got} on a pin the contract does not list")
    return errs


def check_pairs(expected, adjacent, single_ended=()):
    """Every *_P net has its *_N, and `adjacent(pin_a, pin_b)` is true for their pins (side by side on the
    connector). `single_ended`: nets that end in _N but are active-low signals, not pair halves (INT_N)."""
    errs = []
    by_net = {n: p for p, n in expected.items()}
    for net, pin in by_net.items():
        m = re.match(r"(.*)_P$", net)
        if not m:
            continue
        mate = m.group(1) + "_N"
        if mate not in by_net:
            errs.append(f"{net} on {pin} has no {mate}")
        elif not adjacent(pin, by_net[mate]):
            errs.append(f"{net} ({pin}) and {mate} ({by_net[mate]}) are not adjacent")
    for net in by_net:
        if net.endswith("_N") and net[:-2] + "_P" not in by_net and net not in single_ended:
            errs.append(f"{net} has no {net[:-2]}_P")
    return errs


def main(argv):
    """link_contract.py SPEC.py: SPEC defines EXPECTED {pin: net}, INSTANCES [(netlist, ref, prefix)], and
    optionally ALLOW_NC, SHARED, ADJACENT(pin_a, pin_b) and SINGLE_ENDED. Paths are relative to the current
    directory."""
    import runpy
    spec = runpy.run_path(argv[1])
    errs = check(spec["EXPECTED"], spec["INSTANCES"], spec.get("ALLOW_NC", ()), spec.get("SHARED", ()))
    if "ADJACENT" in spec:
        errs += check_pairs(spec["EXPECTED"], spec["ADJACENT"], spec.get("SINGLE_ENDED", ()))
    for e in errs:
        print("LINK:", e)
    print(f"link contract: {len(spec['INSTANCES'])} connector instances, {len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
