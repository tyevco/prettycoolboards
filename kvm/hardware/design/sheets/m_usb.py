"""Module: host USB-B 3.0 inputs, the SuperSpeed (HD3SS3212) and USB 2 (TS3USB221A) select trees, and the TUSB522P
redriver between the trees and the upstream link. See SPEC.md §5.2.

  * Direction: SS_TX flows away from the base (the hub's upstream transmitter toward the selected host), so at a
    host's USB-B (device side) it lands on the receptacle's SSTX pins; the host's transmitter arrives on SSRX and
    flows toward the base as SS_RX.
  * TUSB522P channel 1: RX1 = SS_TX from the upstream link, TX1 -> 100n AC caps -> the tree (USS_TX). Channel 2:
    RX2 = the tree (USS_RX), TX2 -> 100n AC caps -> SS_RX on the upstream link. Each redriver input is AC coupled by
    the stage before it (the hub's caps on the base, a host's own caps, the next module's TX caps). EQ / DE float
    (mid: 6 dB EQ), OS low (0.9 V swing): bring-up tunes these (SPEC §11). EN_RXD: 4.7k pull-up + RD_EN.
  * HD3SS3212: A = toward the redriver, B / C = the two inputs (SEL L = B). Channel 0 carries the TX direction,
    channel 1 the RX direction. ~OE tied low. Unselected ports are held by the part's 20k pull-downs.
  * TS3USB221A: D = toward the link, 1D / 2D = the two inputs (S L = 1D). ~OE tied low. USB 2 is not redriven:
    SPEC §9 budgets it and bring-up measures how many hops it survives.
  * USB-B VBUS only senses the host (VBUS_DETp = VBUS / 2); nothing is powered from it.
  * ESD: TPD4E05U06 on the SuperSpeed pairs, USBLC6-2SC6 on D+/D- and VBUS, at each receptacle.
"""

import nets
from sheets.parts import cap, esd4, res
from sheets.symbols import (HD3SS3212, HD3SS3212_FIELDS, TS3USB221A, TS3USB221A_FIELDS, TUSB522P,
                            TUSB522P_FIELDS)

SYMBOLS = [HD3SS3212, TS3USB221A, TUSB522P]

USB3B_FP_NAME = "USB3_B_Receptacle_Xunpu_USB-306BWD-ARW_Horizontal"
USB3B_FP = "kvm:" + USB3B_FP_NAME
USB3B_FIELDS = {"MPN": "USB-306BWD-ARW", "Manufacturer": "XUNPU", "LCSC": "C2895032"}


def footprints(fpgen, lib_dir):
    """XUNPU USB-306BWD-ARW (USB 3.0 type B, right angle, through-hole), from its drawing's recommended PCBA layout
    (top view). Origin: midway between the two 2.30 mm shell holes; the mating face (connector front edge) is at
    y = +10.30, toward +y. Pins 1-4 (0.92 mm holes) at x +-1.25, y -4.71 (2, 1) and -2.71 (3, 4); pins 5-9
    (0.70 mm) at y -6.71, x -4.25 / -2.50 / 0 / 2.50 / 4.25. Shell holes (SH) at x +-6.02."""
    pcbnew = fpgen.pcbnew
    fp = fpgen.Footprint(USB3B_FP_NAME, "USB 3.0 type B receptacle, right angle, through-hole (XUNPU "
                         "USB-306BWD-ARW, LCSC C2895032), from the maker's recommended PCBA layout",
                         "USB 3.0 B receptacle THT right angle", smd=False)
    for num, x, y in (("1", 1.25, -4.71), ("2", -1.25, -4.71), ("3", -1.25, -2.71), ("4", 1.25, -2.71)):
        fp.tht(num, x, y, 1.50, 0.92, shape="rect" if num == "1" else "circle")
    for num, x in zip("56789", (-4.25, -2.50, 0.0, 2.50, 4.25)):
        fp.tht(num, x, -6.71, 1.20, 0.70)
    for x in (-6.02, 6.02):
        fp.tht("SH", x, 0.0, 3.30, 2.30)
    hx, y0, y1 = 6.0, -8.0, 10.30          # body 12.00 wide, 18.30 deep from the front edge
    fp.fab_rect(-hx, y0, hx, y1)
    fp.line(pcbnew.F_SilkS, -hx - 0.1, y0 - 0.1, hx + 0.1, y0 - 0.1)
    for x in (-hx - 0.1, hx + 0.1):
        fp.line(pcbnew.F_SilkS, x, y0 - 0.1, x, -2.0)
        fp.line(pcbnew.F_SilkS, x, 2.0, x, y1 - 0.5)
    fp.pin1_dot(2.6, -4.71)
    fp.courtyard_rect(-7.95, y0 - 0.25, 7.95, y1 + 0.25)   # the shell pads reach x +-7.67
    fp.save(lib_dir)


def ss(name, ch):
    """SuperSpeed net of tree node `name`, ch in TX_P/TX_N/RX_P/RX_N."""
    if name.startswith("P"):
        return f"UP{name[1:]}_SS{ch}"
    if name == "DN":
        return f"DN_SS_{ch}"
    if name == "COM":
        return f"USS_{ch}"
    return f"USS_{name}_{ch}"


def hs(name, pol):
    if name.startswith("P"):
        return f"UP{name[1:]}_D_{pol}"
    if name == "DN":
        return f"DN_USB_D_{pol}"
    if name == "COM":
        return f"USB_D_{pol}"
    return f"UD_{name}_{pol}"


def host_port(d, p):
    u = f"UP{p}"
    d.group(f"Host {p}: USB-B 3.0 (J5{p}) with ESD", f"VBUS_DET{p} = VBUS / 2 (100k / 100k).", anchor=f"J5{p}")
    d.add(f"J5{p}", "Connector:USB3_B", "USB3_B", USB3B_FP,
          pins={"VBUS": f"{u}_VBUS", "D-": f"{u}_D_N", "D+": f"{u}_D_P", "GND": "GND", "DRAIN": "GND",
                "SHIELD": "GND", "SSTX-": f"{u}_SSTX_N", "SSTX+": f"{u}_SSTX_P", "SSRX-": f"{u}_SSRX_N",
                "SSRX+": f"{u}_SSRX_P"},
          description="USB 3.0 type B receptacle, right angle", fields=USB3B_FIELDS)
    esd4(d, f"D5{p}1", f"{u}_SSTX_P", f"{u}_SSTX_N", f"{u}_SSRX_P", f"{u}_SSRX_N")
    d.add(f"D5{p}2", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
          pins={"1": f"{u}_D_P", "6": f"{u}_D_P", "3": f"{u}_D_N", "4": f"{u}_D_N", "5": f"{u}_VBUS",
                "2": "GND"},
          fields={"MPN": "USBLC6-2SC6", "Manufacturer": "STMicroelectronics", "LCSC": "C7519"})
    res(d, f"R5{p}0", "100k", f"{u}_VBUS", f"VBUS_DET{p}")
    res(d, f"R5{p}1", "100k", f"VBUS_DET{p}", "GND")


def ss_mux(d, k, a, b, sel, out):
    ref = f"U5{k}"
    d.group(f"SuperSpeed select {k}: {a} | {b} -> {out} ({sel})", "", anchor=ref)
    pins = {"VCC": "+3V3", "GND": "GND", "~{OE}": "GND", "SEL": sel, "RSVD1": None, "RSVD2": None}
    for port, node in (("B", a), ("C", b), ("A", out)):
        pins[f"{port}0p"], pins[f"{port}0n"] = ss(node, "TX_P"), ss(node, "TX_N")
        pins[f"{port}1p"], pins[f"{port}1n"] = ss(node, "RX_P"), ss(node, "RX_N")
    d.add(ref, "kvm:HD3SS3212", "HD3SS3212", HD3SS3212["footprint"], pins=pins, fields=HD3SS3212_FIELDS)
    cap(d, f"C5{k}", "100n", "+3V3", "GND", near=f"{ref}.6")


def hs_mux(d, k, a, b, sel, out):
    ref = f"U5{k + 4}"
    d.group(f"USB 2 select {k}: {a} | {b} -> {out} ({sel})", "", anchor=ref)
    d.add(ref, "kvm:TS3USB221A", "TS3USB221A", TS3USB221A["footprint"],
          pins={"VCC": "+3V3", "GND": "GND", "~{OE}": "GND", "S": sel,
                "1D+": hs(a, "P"), "1D-": hs(a, "N"), "2D+": hs(b, "P"), "2D-": hs(b, "N"),
                "D+": hs(out, "P"), "D-": hs(out, "N")},
          fields=TS3USB221A_FIELDS)
    cap(d, f"C5{k + 4}", "100n", "+3V3", "GND", near=f"{ref}.10")


def build(d):
    d.sheet("usb", "usb.kicad_sch", "USB: host USB-B ports, select trees, redriver")
    # the trees name host nodes P1..; the receptacle's SSTX pins carry the TX direction
    for p in range(1, d.ports + 1):
        host_port(d, p)
    for k, (a, b, sel, out) in enumerate(nets.mux_tree(d.ports), start=1):
        ss_mux(d, k, a, b, sel, out)
    for k, (a, b, sel, out) in enumerate(nets.mux_tree(d.ports), start=1):
        hs_mux(d, k, a, b, sel, out)

    d.group("USB 3 redriver: TUSB522P between the upstream link and the SuperSpeed tree",
            "CH1 toward the hosts, CH2 toward the base; 100n AC caps on both outputs.", anchor="U59")
    d.add("U59", "kvm:TUSB522P", "TUSB522P", TUSB522P["footprint"],
          pins={"RX1P": "SS_TX_P", "RX1N": "SS_TX_N", "TX1P": "RD_TX1_P", "TX1N": "RD_TX1_N",
                "RX2P": "USS_RX_P", "RX2N": "USS_RX_N", "TX2P": "RD_TX2_P", "TX2N": "RD_TX2_N",
                "EN_RXD": "RD_EN", "EQ1": None, "DE1": None, "OS1": None, "EQ2": None, "DE2": None, "OS2": None,
                "RSV": None, "NC6": None, "NC7": None, "NC18": None, "NC24": None, "VCC": "+3V3", "GND": "GND"},
          fields=TUSB522P_FIELDS)
    cap(d, "C590", "100n", "+3V3", "GND", near="U59.1")
    cap(d, "C591", "100n", "+3V3", "GND", near="U59.13")
    res(d, "R590", "4.7k", "+3V3", "RD_EN")
    cap(d, "C592", "100n", "RD_TX1_P", "USS_TX_P")
    cap(d, "C593", "100n", "RD_TX1_N", "USS_TX_N")
    cap(d, "C594", "100n", "RD_TX2_P", "SS_RX_P")
    cap(d, "C595", "100n", "RD_TX2_N", "SS_RX_N")
