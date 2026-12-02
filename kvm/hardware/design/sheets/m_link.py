"""Module: the two link slots. J70 faces the base (upstream), J71 the next module (downstream). Both are vertical
PCIe x8 card-edge slots with our own pinout (nets.LINK_PINS); a passive bridge's gold-finger tabs join neighbours.
Power, ground, the control bus, INT_N and the monitor HPD run straight through; everything else is per hop, and
the downstream slot's nets carry the DN_ prefix (nets.link_net). See SPEC.md §4.
"""

import nets
from sheets.symbols import link_symbol

SLOT_FP_NAME = "PCIe_x8_Vertical_THT_Foxconn_2EG04927"
SLOT_FP = "kvm:" + SLOT_FP_NAME
SLOT_FIELDS = {"MPN": "2EG04927-D2DB-DF", "Manufacturer": "Foxconn", "LCSC": "C5141736"}
SLOT_DS = "Foxconn customer drawing 203-0000-1369 rev B (2EG0xx27-D2Dx PCI Express, vertical through-hole)"


def slot_x(n):
    """x of contact position n (A or B) on the slot and on a PCIe card's fingers: 1.0 mm pitch with a 3.0 mm jump
    over the key between positions 11 and 12 (as KiCad's Connector_PCBEdge:BUS_PCIexpress_x8)."""
    return float(n - 1) if n <= 11 else float(n + 1)


SLOT_PEGS = ((11.65, 0.0), (51.80, 0.0))     # 2 x NPTH 2.35: 1.65 past A11, 40.15 apart (2EG049xx DIM. D)


def footprints(fpgen, lib_dir):
    """The 98-position vertical slot, from the drawing's recommended PCB layout (top view, key to the right of
    position 11). Origin: position 1 on the slot's centre line. Four staggered tail rows of 0.70 mm holes: A even at
    y -3.25, A odd -1.25, B odd +1.25, B even +3.25. The A side is the card's B.Cu fingers, the B side its F.Cu
    fingers, as in KiCad's BUS_PCIexpress_x8."""
    pcbnew = fpgen.pcbnew
    fp = fpgen.Footprint(SLOT_FP_NAME, "Vertical PCI Express x8 card-edge slot, 98 contacts, 1.0 mm pitch, "
                         "through-hole, 4 staggered tail rows (Foxconn 2EG04927-D2DB-DF). " + SLOT_DS,
                         "PCIe x8 slot vertical THT 98 1.0mm", smd=False)
    for side, sign in (("A", -1.0), ("B", 1.0)):
        for n in range(1, 50):
            y = sign * (1.25 if n % 2 else 3.25)
            fp.tht(f"{side}{n}", slot_x(n), y, 1.10, 0.70, shape="rect" if side + str(n) == "A1" else "circle")
    for x, y in SLOT_PEGS:
        fp.npth(x, y, 2.35)
    x0, x1, hy = -3.0, 53.0, 3.9            # body: DIM. A 56.00 long, 7.8 wide
    fp.fab_rect(x0, -hy, x1, hy)
    fp.silk_rect(x0 - 0.1, -hy - 0.1, x1 + 0.1, hy + 0.1)
    fp.pin1_dot(-1.3, -1.25)
    fp.courtyard_rect(x0 - 0.25, -hy - 0.25, x1 + 0.25, hy + 0.25)
    fp.line(pcbnew.F_Fab, 11.5, -hy, 11.5, hy, 0.1)      # key
    fp.save(lib_dir)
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
