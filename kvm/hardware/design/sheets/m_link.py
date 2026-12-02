"""Module: the two link slots. J70 faces the base (upstream), J71 the next module (downstream). Both are vertical
PCIe x8 card-edge slots with our own pinout (nets.LINK_PINS); a passive bridge's gold-finger tabs join neighbours.
Power, ground, the control bus, INT_N and the monitor HPD run straight through; everything else is per hop, and
the downstream slot's nets carry the DN_ prefix (nets.link_net). See SPEC.md §4.
"""

import nets
from sheets.symbols import link_symbol

SLOT_FP = "kvm:PCIe_x8_Vertical_THT_P1.0mm"     # generated in phase 3 from the Samtec PCIE-098-02 land pattern
SLOT_FIELDS = {"MPN": "PCIE-098-02-F-D-TH", "Manufacturer": "Samtec", "LCSC": ""}
SLOT = link_symbol("KVM_LINK_SLOT", "KVM link: vertical PCIe x8 card-edge slot (98 contacts), our own pinout",
                   SLOT_FP)
SYMBOLS = [SLOT]


def slot(d, ref, down, value):
    d.add(ref, "kvm:KVM_LINK_SLOT", value, SLOT_FP,
          pins={pad: nets.link_net(fn, down) for pad, fn in nets.LINK_PINS.items()}, fields=SLOT_FIELDS)


def build(d):
    d.sheet("link", "link.kicad_sch", "Link: upstream and downstream slots")
    d.group("Upstream link (toward the base): J70",
            "Video H1/H2 leaves here (retimer outputs), SS_TX arrives (to the redriver), SS_RX leaves, USB_D both ways.\n"
            "ENUM arrives from the upstream board's DN_ENUM (or the base).", anchor="J70")
    slot(d, "J70", False, "LINK_UP")
    d.group("Downstream link (toward the next module): J71",
            "DN_ nets: the next module's video and USB enter the select trees as the last input; DN_ENUM goes out.",
            anchor="J71")
    slot(d, "J71", True, "LINK_DN")
