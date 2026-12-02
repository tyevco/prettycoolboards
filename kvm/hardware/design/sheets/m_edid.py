"""Module: EDID emulation, one 24LC02 per host port and head. See SPEC.md §6.

  * While port p is idle its host reads the module's copy of the monitor's EDID: the PCA9306 joins the host's 5 V
    DDC (Hh Pp _SCL/SDA) to a local 3.3 V bus with the EEPROM. When port p is selected the MCU pulls EDID_ENp low,
    the PCA9306 opens, and the host's DDC reaches the monitor through the select tree and the retimers (EDID, SCDC
    at 0x54 and HDCP at 0x74 all pass).
  * PCA9306 (TI SCPS113, DCU VSSOP-8): 1 GND, 2 VREF1, 3 SCL1, 4 SDA1, 5 SDA2, 6 SCL2, 7 VREF2, 8 EN. VREF1 =
    +3V3; VREF2 tied to EN and pulled up through 200k to the host's HDMI +5V (datasheet §8.2.1, Fig. 13); an open
    drain MCU pin (FT, 5 V tolerant) pulls the node low to disable. No host +5V (host off) = disabled.
  * EDID_ENp is one node for both heads of port p (the MCU switches a host's two cables together).
  * The MCU writes each EEPROM through the TCA9548A (0x70) on the local bus: channel (h-1)*4 + (p-1). WP is tied
    low (writable): a host that writes 0x50 would overwrite its copy; the MCU re-checks the copy on every select.
  * 24LC02B (Microchip DS21709, TSSOP-8): 1-3 A0-A2 (GND: 0x50), 4 VSS, 5 SDA, 6 SCL, 7 WP, 8 VCC.
"""

import nets
from sheets.parts import HEAD2, cap, res

EEPROM_FIELDS = {"MPN": "24LC02BT-I/ST", "Manufacturer": "Microchip", "LCSC": ""}
LVL_FIELDS = {"MPN": "PCA9306DCUR", "Manufacturer": "Texas Instruments", "LCSC": ""}
MUX_FIELDS = {"MPN": "TCA9548APWR", "Manufacturer": "Texas Instruments", "LCSC": ""}


def edid_port(d, h, p):
    x = HEAD2 if h == 2 else {}
    e = f"E{h}{p}"
    d.group(f"Head {h}, host {p}: EDID EEPROM U3{h}{p} + DDC gate U4{h}{p}"
            + (" (variant 2H)" if h == 2 else ""), "", anchor=f"U4{h}{p}")
    d.add(f"U4{h}{p}", "Interface:PCA9306", "PCA9306", "Package_SO:VSSOP-8_2.3x2mm_P0.5mm",
          pins={"GND": "GND", "VREF1": "+3V3", "SCL1": f"{e}_SCL", "SDA1": f"{e}_SDA",
                "SCL2": f"H{h}P{p}_SCL", "SDA2": f"H{h}P{p}_SDA", "VREF2": f"EDID_EN{p}", "EN": f"EDID_EN{p}"},
          fields={**LVL_FIELDS, **x})
    res(d, f"R3{h}{p}0", "200k", f"H{h}P{p}_5V", f"EDID_EN{p}", extra=x)
    d.add(f"#FLG1{h}{p}", "power:PWR_FLAG", "PWR_FLAG", "", pins={"1": f"H{h}P{p}_5V"}, in_bom=False,
          on_board=False, rot=90)                   # the host drives its HDMI +5V (a power input on J.18)
    res(d, f"R3{h}{p}1", "4.7k", "+3V3", f"{e}_SCL", extra=x)
    res(d, f"R3{h}{p}2", "4.7k", "+3V3", f"{e}_SDA", extra=x)
    d.add(f"U3{h}{p}", "Memory_EEPROM:24LC02", "24LC02B", "Package_SO:TSSOP-8_4.4x3mm_P0.65mm",
          pins={"A0": "GND", "A1": "GND", "A2": "GND", "GND": "GND", "WP": "GND", "VCC": "+3V3",
                "SDA": f"{e}_SDA", "SCL": f"{e}_SCL"},
          fields={**EEPROM_FIELDS, **x})
    cap(d, f"C3{h}{p}", "100n", "+3V3", "GND", extra=x, near=f"U3{h}{p}.8")


def build(d):
    d.sheet("edid", "edid.kicad_sch", "EDID emulation: EEPROM and DDC gate per host port")
    d.group("EDID I2C mux: TCA9548A (0x70) on the local bus", "Channel (h-1)*4 + (p-1); ~RESET pulled up.",
            anchor="U300")
    pins = {"VCC": "+3V3", "GND": "GND", "A0": "GND", "A1": "GND", "A2": "GND", "~{RESET}": "EMUX_RST_N",
            "SCL": "LOC_SCL", "SDA": "LOC_SDA"}
    for ch in range(8):
        pins[f"SC{ch}"] = pins[f"SD{ch}"] = None
    for h in range(1, d.heads + 1):
        for p in range(1, d.ports + 1):
            ch = nets.edid_channel(h, p)
            pins[f"SC{ch}"], pins[f"SD{ch}"] = f"E{h}{p}_SCL", f"E{h}{p}_SDA"
    d.add("U300", "Interface_Expansion:TCA9548APWR", "TCA9548A", "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm",
          pins=pins, fields=MUX_FIELDS)
    cap(d, "C300", "100n", "+3V3", "GND", near="U300.24")
    res(d, "R300", "10k", "+3V3", "EMUX_RST_N")
    for h in range(1, d.heads + 1):
        for p in range(1, d.ports + 1):
            edid_port(d, h, p)
    d.group("Power flags", "EDID_ENp feeds the PCA9306s' VREF2 (a power input) through the 200k pull-ups.")
    for p in range(1, d.ports + 1):
        d.add(f"#FLG3{p}", "power:PWR_FLAG", "PWR_FLAG", "", pins={"1": f"EDID_EN{p}"}, in_bom=False,
              on_board=False, rot=90)
