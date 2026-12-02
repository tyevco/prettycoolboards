"""Bridge (and hop-emulator bridge): a passive board with two gold-finger tabs, J1 into the left board's slot and
J2 into the right board's. Every contact runs straight across: tab pad An to tab pad An, Bn to Bn (both slots face
the same way on their boards, SPEC §4). The hop emulator has the same netlist with long serpentine pairs (layout),
standing in for the loss of several hops on the bench. The fingers are KiCad's PCIe x8 card edge
(Connector_PCBEdge:BUS_PCIexpress_x8: A1..A49 / B1..B49, 1.0 mm pitch, key after 11), 1.57 mm board, hard gold."""

import nets
from sheets.parts import pwr_flag
from sheets.symbols import link_symbol

EDGE_FP = "Connector_PCBEdge:BUS_PCIexpress_x8"
# J1's pins all on the right, J2's all on the left, in the same order: each net is one straight wire
EDGE_L = link_symbol("KVM_LINK_EDGE_L", "KVM link: PCIe x8 gold-finger tab (98 pads), pins drawn on the right",
                     EDGE_FP, side="R")
EDGE_R = link_symbol("KVM_LINK_EDGE_R", "KVM link: PCIe x8 gold-finger tab (98 pads), pins drawn on the left",
                     EDGE_FP, side="L")
SYMBOLS = [EDGE_L, EDGE_R]


def build(d):
    d.sheet("bridge", "bridge.kicad_sch", "Bridge: two gold-finger tabs, straight through")
    d.group("Two tabs, straight through", "J1 into the left board's slot, J2 into the right board's.", anchor="J1")
    for ref, sym in (("J1", "KVM_LINK_EDGE_L"), ("J2", "KVM_LINK_EDGE_R")):
        d.add(ref, f"kvm:{sym}", "LINK_TAB", EDGE_FP,
              pins={pad: nets.link_net(fn) for pad, fn in nets.LINK_PINS.items()}, in_bom=False,
              description="Gold fingers on the board edge (no part)")
    d.group("Power flags", "VLINK and GND only pass through the bridge (passive pads).")
    pwr_flag(d, "#FLG01", "VLINK")
    pwr_flag(d, "#FLG02", "GND")
