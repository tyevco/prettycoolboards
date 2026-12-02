"""Link contract for tools/link_contract.py: every slot and tab on every KVM board carries nets.LINK_PINS.

usage (repo root): python3 tools/link_contract.py kvm/hardware/design/link_spec.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import nets  # noqa: E402

K = "kvm/hardware/kicad"
EXPECTED = dict(nets.LINK_PINS)
SHARED = list(nets.LINK_SHARED)
INSTANCES = [
    (f"{K}/base/prettycool-kvm-base.net", "J90", ""),
    (f"{K}/module2/prettycool-kvm-module2.net", "J70", ""),
    (f"{K}/module2/prettycool-kvm-module2.net", "J71", nets.DOWN_PREFIX),
    (f"{K}/module4/prettycool-kvm-module4.net", "J70", ""),
    (f"{K}/module4/prettycool-kvm-module4.net", "J71", nets.DOWN_PREFIX),
    (f"{K}/bridge/prettycool-kvm-bridge.net", "J1", ""),
    (f"{K}/bridge/prettycool-kvm-bridge.net", "J2", ""),
    (f"{K}/bridge-hop/prettycool-kvm-bridge-hop.net", "J1", ""),
    (f"{K}/bridge-hop/prettycool-kvm-bridge-hop.net", "J2", ""),
]
ADJACENT = nets.link_adjacent
SINGLE_ENDED = ["INT_N"]                  # the control bus's open-drain interrupt, not a pair half
