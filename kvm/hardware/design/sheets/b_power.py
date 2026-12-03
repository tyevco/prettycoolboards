"""Base: USB-C PD sink (CH224K asks for 20 V), the VLINK load switch, and the base rails. See SPEC.md §3.

  * CH224K (WCH CH224 datasheet V2.0, Table 4-2, §6.2 / Fig. 7-1): 1 VDD (3.0-3.6 V: series 1k from VBUS + 1 uF,
    the chip clamps it), 2 CFG2, 3 CFG3, 4 DP, 5 DM, 6 CC2, 7 CC1, 8 VBUS (voltage sense, series 10k), 9 CFG1,
    10 PG (open drain, active low, 13.5 V max), EP GND. Single-resistor mode with CFG1 open asks for 20 V; CFG2 and
    CFG3 tied to GND. The CH224K presents Rd itself: no 5.1k on CC. DP/DM are left to the ESP32 (not used for
    BC1.2 / QC requests), so the USB-C also carries the console / firmware-update USB.
  * PG -> PD_PG_N (10k to +3V3, ESP32 IO17). The ESP32 turns VLINK on (VLINK_EN) only when PG says 20 V is there.
  * VLINK switch: AO3401A P-FET (-30 V, VGS +-12 V), gate pulled to VBUS_PD by 100k and down through 100k by an
    AO3400A when VLINK_EN is high: VGS = -10 V at 20 V. VLINK_EN has a 100k pull-down (off in reset). The chain's
    modules draw about 0.9 A at 20 V (8 x 2.3 W): 50 mW in the P-FET.
  * +3V3 (ESP32, base retimers, taps): TPS54302 from VBUS_PD, so the controller runs at 5 V before negotiation.
    +5V (hub, four downstream ports at 0.5 A, monitor +5V): TPS54302 from VLINK, 100k / 13.7k -> 4.95 V, 15 uH.
    +1V2 (base retimers): TLV62569 from +3V3.
"""

from sheets.m_power import buck_1v2, buck_3v3
from sheets.parts import cap, pwr_flag, res

PD_FIELDS = {"MPN": "CH224K", "Manufacturer": "WCH (Jiangsu Qin Heng)", "LCSC": "C970725"}
FET_P = {"MPN": "AO3401A", "Manufacturer": "Alpha & Omega Semiconductor", "LCSC": "C15127"}
FET_N = {"MPN": "AO3400A", "Manufacturer": "Alpha & Omega Semiconductor", "LCSC": "C20917"}


def build(d):
    d.sheet("power", "power.kicad_sch", "Power: USB-C PD sink, VLINK switch, rails")
    d.power("PD_VDD")       # the CH224K's own 3.3 V supply, clamped inside the chip, fed through R1 (a rail)
    d.group("USB-C power input (J1) with ESD", "16P USB 2.0 receptacle: VBUS 3 A at 20 V (60 W PD). D1 USBLC6 clamps D+/D- to +3V3 (its VBUS pin is "
            "rated 5.5 V, so it cannot sit on a 20 V VBUS); D2 SMAJ24A clamps VBUS.", anchor="J1")
    d.add("J1", "Connector:USB_C_Receptacle_USB2.0_16P", "TYPE-C-31-M-12",
          "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
          pins={"A4": "VBUS_PD", "A1": "GND", "SH": "GND", "A5": "PD_CC1", "B5": "PD_CC2",
                "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DN", "B7": "USB_DN", "A8": None, "B8": None},
          fields={"MPN": "TYPE-C-31-M-12", "Manufacturer": "Korean Hroparts Elec", "LCSC": "C165948"})
    d.add("D1", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
          pins={"1": "USB_DP", "6": "USB_DP", "3": "USB_DN", "4": "USB_DN", "5": "+3V3", "2": "GND"},
          fields={"MPN": "USBLC6-2SC6", "Manufacturer": "STMicroelectronics", "LCSC": "C7519"})
    d.add("D2", "Diode:SMAJ24A", "SMAJ24A", "Diode_SMD:D_SMA", pins={"1": "VBUS_PD", "2": "GND"}, rot=270,
          description="400 W unidirectional TVS, 24 V VRWM, SMA (cathode = pin 1 to VBUS)",
          fields={"MPN": "SMAJ24A", "Manufacturer": "Littelfuse", "LCSC": ""})
    cap(d, "C1", "10u/25V", "VBUS_PD", "GND")

    d.group("PD sink: CH224K, 20 V request (CFG1 open)", "", anchor="U1")
    d.add("U1", "Interface_USB:CH224K", "CH224K", "Package_SO:SSOP-10-1EP_3.9x4.9mm_P1mm_EP2.1x3.3mm_ThermalVias",
          pins={"VDD": "PD_VDD", "CFG1": None, "CFG2": "GND", "CFG3": "GND", "DP": None, "DM": None,
                "CC1": "PD_CC1", "CC2": "PD_CC2", "VBUS": "PD_VSNS", "PG": "PD_PG_N", "GND": "GND"},
          fields=PD_FIELDS)
    res(d, "R1", "1k", "VBUS_PD", "PD_VDD")
    cap(d, "C2", "1u", "PD_VDD", "GND", near="U1.1")
    res(d, "R2", "10k", "VBUS_PD", "PD_VSNS")
    res(d, "R3", "10k", "+3V3", "PD_PG_N")

    d.group("VLINK load switch: AO3401A, enabled by the ESP32 (VLINK_EN)", "", anchor="Q1")
    d.add("Q1", "Transistor_FET:AO3401A", "AO3401A", "Package_TO_SOT_SMD:SOT-23",
          pins={"S": "VBUS_PD", "D": "VLINK", "G": "VLINK_G"}, fields=FET_P)
    res(d, "R4", "100k", "VBUS_PD", "VLINK_G")
    res(d, "R5", "100k", "VLINK_G", "VLINK_GD")
    d.add("Q2", "Transistor_FET:AO3400A", "AO3400A", "Package_TO_SOT_SMD:SOT-23",
          pins={"G": "VLINK_EN", "D": "VLINK_GD", "S": "GND"}, fields=FET_N)
    res(d, "R6", "100k", "VLINK_EN", "GND")
    cap(d, "C3", "10u/25V", "VLINK", "GND")

    buck_3v3(d, 6, "VBUS_PD", "+3V3", "10u", "100k", "22k", "+3V3")
    buck_3v3(d, 7, "VLINK", "+5V", "15u", "100k", "13.7k", "+5V")
    buck_1v2(d, 8)

    d.group("Power flags", "VBUS_PD from the receptacle, VLINK from the P-FET, the rails from the inductors.")
    for i, net in enumerate(["VBUS_PD", "GND", "VLINK", "+3V3", "+5V", "+1V2", "PD_VDD"], start=1):
        pwr_flag(d, f"#FLG0{i}", net)
