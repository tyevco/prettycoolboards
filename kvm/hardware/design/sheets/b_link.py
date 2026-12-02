"""Base: the one link slot (J90), toward module 1. Same slot and pinout as the modules' (nets.LINK_PINS); the base
is the top of the chain, so it carries the plain (upstream-side) names: video H1/H2 arrives here from module 1's
retimers, SS_TX leaves (hub upstream TX), SS_RX and USB_D come back, ENUM goes to module 1. VLINK leaves through the
base's load switch (b_power). See SPEC.md §4."""

import nets
from sheets.m_link import SLOT, SLOT_FIELDS, SLOT_FP, footprints  # noqa: F401  (the slot's footprint)

SYMBOLS = [SLOT]


def build(d):
    d.sheet("link", "link.kicad_sch", "Link: slot to module 1")
    d.group("Link to module 1: J90", "VLINK 3 contacts (about 1.1 A each); the bridge plugs in from above.",
            anchor="J90")
    d.add("J90", "kvm:KVM_LINK_SLOT", "LINK", SLOT_FP,
          pins={pad: nets.link_net(fn) for pad, fn in nets.LINK_PINS.items()}, fields=SLOT_FIELDS)
