"""The KVM's net contract: the link pinout every board shares, the power nets, the MCU pin maps and the I2C map.

The architecture of record is SPEC.md next to this file. build.py, check_contract.py, link_check.py and (later)
layout.py and the firmware pin headers read this file; change the pinout here and nowhere else.
"""

REV = "A"
DATE = "2026-12-01"

POWER_NETS = ["GND", "+3V3", "+1V2", "+5V", "VLINK", "VBUS_PD", "+3V3_HUB", "+1V1_HUB"]

# --------------------------------------------------------------------------------------------- the link
# One link joins two neighbouring boards through a passive bridge: a vertical PCIe x8 card-edge slot on each board
# (98 contacts, A1..A49 / B1..B49, key between 11 and 12), the bridge's gold-finger tabs in both. The pinout is
# ours, not PCIe's. Names are per hop and by function, not direction:
#   * video (H1_*, H2_*) flows toward the base; SS_TX flows away from the base (the hub's upstream TX toward the
#     selected host), SS_RX toward the base; USB_D is the USB 2 pair.
#   * H1_SCL/H1_SDA (H2_*) are the DDC of one hop: each module's retimer repeats DDC between hops.
#   * ENUM is the auto-addressing daisy line of one hop (base -> module 1 -> module 2 ...).
# On a module the upstream slot (toward the base) carries these names and the downstream slot the same names with
# DOWN_PREFIX, except LINK_SHARED: power, ground, the control bus and the monitor HPD run the length of the chain.
DOWN_PREFIX = "DN_"
LINK_SHARED = ["GND", "VLINK", "SCL", "SDA", "INT_N", "H1_HPD", "H2_HPD"]


def _link_pins():
    a = {1: "VLINK", 2: "VLINK", 3: "VLINK", 4: "GND", 5: "SCL", 6: "SDA", 7: "INT_N", 8: "ENUM", 9: "GND",
         10: "H1_HPD", 11: "GND"}
    b = {1: "VLINK", 2: "VLINK", 3: "VLINK", 4: "GND", 5: "H1_SCL", 6: "H1_SDA", 7: "GND", 8: "H2_SCL",
         9: "H2_SDA", 10: "H2_HPD", 11: "GND"}

    def pairs(side, names):
        """From position 12: G, P, N, G per pair (a ground on each side of every pair), then ground to 49."""
        pos = 12
        for n in names:
            side[pos] = "GND"
            side[pos + 1] = n + "_P"
            side[pos + 2] = n + "_N"
            side[pos + 3] = "GND"
            pos += 4
        while pos <= 49:
            side[pos] = "GND"
            pos += 1

    pairs(a, ["H1_D0", "H1_D1", "H1_D2", "H1_CK", "SS_TX", "USB_D"])
    pairs(b, ["H2_D0", "H2_D1", "H2_D2", "H2_CK", "SS_RX"])
    out = {f"A{k}": v for k, v in sorted(a.items())}
    out.update({f"B{k}": v for k, v in sorted(b.items())})
    return out


LINK_PINS = _link_pins()
assert len(LINK_PINS) == 98

# the high-speed pairs of one link: (base name, class)
LINK_PAIRS = ([(f"H{h}_{l}", "HDMI") for h in (1, 2) for l in ("D0", "D1", "D2", "CK")]
              + [("SS_TX", "USB3"), ("SS_RX", "USB3"), ("USB_D", "USB2")])


def link_net(name, down=False):
    """The board net for link function `name` on the upstream (down=False) or downstream slot."""
    if not down or name in LINK_SHARED:
        return name
    return DOWN_PREFIX + name


def link_adjacent(a, b):
    """Two slot pins are side by side (same side, consecutive positions)."""
    return a[0] == b[0] and abs(int(a[1:]) - int(b[1:])) == 1


# --------------------------------------------------------------------------------------------- module
MODULE_PORTS = {"module2": 2, "module4": 4}


def mux_tree(ports):
    """The (N+1):1 select tree of one module, the same for video, USB 3 and USB 2: a list of 2:1 stages
    (input_a, input_b, select net, output). Inputs are "P1".."P4" (host ports), "DN" (the downstream link) or the
    output of an earlier stage ("M1".."M3"); the last stage's output is "COM" (toward the retimer / redriver / the
    upstream link). A select line low picks input_a."""
    if ports == 2:
        return [("P1", "P2", "SEL1", "M1"), ("M1", "DN", "SEL2", "COM")]
    if ports == 4:
        return [("P1", "P2", "SEL1", "M1"), ("P3", "P4", "SEL2", "M2"), ("M1", "M2", "SEL3", "M3"),
                ("M3", "DN", "SEL4", "COM")]
    raise ValueError(ports)


def select_lines(ports, port):
    """The select-line levels that route host `port` (1..ports) or "DN" to COM: {net: 0|1}."""
    lv = {}
    target = f"P{port}" if port != "DN" else "DN"
    stages = mux_tree(ports)
    while target != "COM":
        a, b, sel, out = next(s for s in stages if target in s[:2])
        lv[sel] = 0 if target == a else 1
        target = out
    return lv


# STM32G0B1CBT6 (LQFP-48) GPIO -> net, for a 4-port module; module_mcu_pins() drops what a 2-port lacks.
# PA8 / PB15 (UCPD1 CC1/CC2) are kept off inputs that must not see a dead-battery pull-down; the DBCC pins
# (PA9, PA10) are not tied to CC, so UCPD's dead-battery Rd stays off (RM0444 §32.5.2).
MODULE_MCU_PINS = {
    "PB6": "LOC_SCL",       # I2C1 controller: retimers, the EDID I2C mux
    "PB7": "LOC_SDA",
    "PB13": "SCL",          # I2C2 target: the link control bus
    "PB14": "SDA",
    "PC6": "ENUM",          # from the upstream board (pulled down here)
    "PC7": "DN_ENUM",       # to the downstream module
    "PA10": "INT_N",        # open drain, shared down the chain
    "PA0": "SEL1",
    "PA1": "SEL2",
    "PA2": "SEL3",
    "PA3": "SEL4",
    "PB0": "BTN1",
    "PB1": "BTN2",
    "PB2": "BTN3",
    "PB10": "BTN4",
    "PA8": "LED1",
    "PA9": "LED2",
    "PB11": "LED3",
    "PB12": "LED4",
    "PA4": "HPD1",
    "PA5": "HPD2",
    "PA6": "HPD3",
    "PA7": "HPD4",
    "PB3": "EDID_EN1",      # open drain on the PCA9306 EN/VREF2 node (FT pin: 5 V via 200k)
    "PB4": "EDID_EN2",
    "PB5": "EDID_EN3",
    "PB8": "EDID_EN4",
    "PC13": "VBUS_DET1",    # USB-B VBUS / 2
    "PC14": "VBUS_DET2",
    "PC15": "VBUS_DET3",
    "PD0": "VBUS_DET4",
    "PD1": "H5V_DET1",      # head-1 HDMI +5V / 2
    "PD2": "H5V_DET2",
    "PD3": "H5V_DET3",
    "PB9": "H5V_DET4",
    "PA11": "RT_OE",        # both retimers' OE
    "PA12": "RD_EN",        # USB 3 redriver EN_RXD
    "PA13": "SWDIO",
    "PA14": "SWCLK",
    "PA15": "LED_STAT",
    "PF2": "MCU_NRST",
}
# KiCad's STM32G0B1CBTx symbol names the remappable pads after both functions
MODULE_MCU_PIN_NUMBER = {"PA9": "29", "PA10": "32", "PA11": "33", "PA12": "34"}
MODULE_MCU_UNUSED = ["PB15", "PF0", "PF1"]


def module_mcu_pins(ports):
    """GPIO -> net on a module with `ports` host ports; a GPIO whose function the module lacks maps to None."""
    out = {}
    for gpio, net in MODULE_MCU_PINS.items():
        n = net.rstrip("0123456789")
        idx = int(net[len(n):]) if net[len(n):] and n in ("BTN", "LED", "HPD", "EDID_EN", "VBUS_DET",
                                                          "H5V_DET", "SEL") else 0
        out[gpio] = None if idx > ports else net
    for gpio in MODULE_MCU_UNUSED:
        out[gpio] = None
    return out


TMDS181_ADDR = {1: 0x5E, 2: 0x5D}      # 7-bit; head 1 A1A0 = 00, head 2 = 01 (SLASE75D Table 3: BC/BA 8-bit)
EDID_MUX_ADDR = 0x70                   # TCA9548A, A2..A0 = 0
EDID_EEPROM_ADDR = 0x50                # 24LC02 on each EDID bus (the host reads it at 0x50 too)


def edid_channel(head, port):
    """TCA9548A channel of the EDID EEPROM of host `port` on `head`."""
    return (head - 1) * 4 + (port - 1)


# --------------------------------------------------------------------------------------------- base
BASE_MCU_PINS = {                      # ESP32-S3-MINI-1 pin name -> net
    "3V3": "+3V3", "GND": "GND", "EN": "MCU_EN",
    "IO0": "BOOT_N",
    "USB_D-": "USB_DN",                # IO19, the USB-C's D-/D+ (firmware update, CDC console)
    "USB_D+": "USB_DP",                # IO20
    "IO1": "SCL",                      # the link control bus (controller)
    "IO2": "SDA",
    "IO3": "INT_N",                    # strap (JTAG source): harmless with the eFuse unburnt
    "IO4": "ENUM",
    "IO5": "LOC_SCL",                  # base retimers + the monitor DDC taps
    "IO6": "LOC_SDA",
    "IO7": "DDC_TAP1",
    "IO8": "RT_OE",
    "IO9": "MON_HPD1",
    "IO10": "MON_HPD2",
    "IO11": "H1_HPD",
    "IO12": "H2_HPD",
    "IO13": "DDC_TAP2",
    "IO14": "HUB_RST_N",
    "IO15": "HUB_VBUS",
    "IO16": "VLINK_EN",
    "IO17": "PD_PG_N",
    "IO18": "BTN_PREV",
    "IO21": "BTN_NEXT",
    "IO35": "LED_A",
    "IO36": "LED_B",
    "IO37": "REMOTE_TIP",
    "IO38": "REMOTE_RING",
}
BASE_MCU_UNUSED = ["IO26", "IO33", "IO34", "IO39", "IO40", "IO41", "IO42", "IO45", "IO46", "IO47", "IO48",
                   "TXD0", "RXD0"]

ROOT_NOTES = ["PrettyCool KVM rev A -- generated by kvm/hardware/design/build.py from the sheet modules and "
              "nets.py. Do not hand-edit. The architecture of record is kvm/hardware/design/SPEC.md."]
