"""Module: VLINK (20 V from the base, down the chain) -> TPS54302 -> +3V3 -> TLV62569 -> +1V2. See SPEC.md §3.

  * TPS54302DDCR (TI SLVSDR0, SOT-23-6 DDC): 1 GND, 2 SW, 3 VIN, 4 FB, 5 EN, 6 BOOT. 4.5-28 V in, 3 A, 400 kHz,
    VREF 0.596 V. EN floats (internal pull-up: enabled). BOOT 100n to SW. FB 100k / 22k -> 3.30 V. L 10 uH
    (datasheet Table 3 for 3.3 V out), 2 x 22 uF out. VIN 10u/25V + 2.2u/25V.
  * TLV62569DBVR (TI SLVSDP6, SOT-23-5): 1 EN, 2 GND, 3 SW, 4 VIN, 5 FB. 2 A, VREF 0.6 V: FB 100k / 100k -> 1.20 V.
    L 2.2 uH, 2 x 22 uF out, 4.7 uF in (datasheet §9.2).
  * Load (SPEC §3): two TMDS181 at 6 Gbps 150 mA VCC + 350 mA VDD each, four to eight TS3DV642, the HD3SS3212 /
    TS3USB221A trees, TUSB522P ~100 mA, MCU, EEPROMs, LEDs: about 2.3 W per module from VLINK.
"""

from sheets.parts import cap, ind, pwr_flag, res

BUCK_FIELDS = {"MPN": "TPS54302DDCR", "Manufacturer": "Texas Instruments", "LCSC": ""}
LDO_FIELDS = {"MPN": "TLV62569DBVR", "Manufacturer": "Texas Instruments", "LCSC": ""}


def buck_3v3(d, n, vin, vout, l_val, r_top, r_bot, label):
    """TPS54302 block; refs U{n}, C{n}0.., R{n}0.., L{n}."""
    d.group(f"{label}: TPS54302 {vin} -> {vout}", "", anchor=f"U{n}")
    d.add(f"U{n}", "Regulator_Switching:TPS54302", "TPS54302", "Package_TO_SOT_SMD:TSOT-23-6",
          pins={"VIN": vin, "GND": "GND", "EN": None, "BOOT": f"BUCK{n}_BST", "SW": f"BUCK{n}_SW",
                "FB": f"BUCK{n}_FB"},
          fields=BUCK_FIELDS)
    cap(d, f"C{n}0", "10u/25V", vin, "GND", near=f"U{n}.3")
    cap(d, f"C{n}1", "2.2u/25V", vin, "GND", near=f"U{n}.3")
    cap(d, f"C{n}2", "100n", f"BUCK{n}_BST", f"BUCK{n}_SW")
    ind(d, f"L{n}", l_val, f"BUCK{n}_SW", vout)
    res(d, f"R{n}0", r_top, vout, f"BUCK{n}_FB")
    res(d, f"R{n}1", r_bot, f"BUCK{n}_FB", "GND")
    cap(d, f"C{n}3", "22u", vout, "GND")
    cap(d, f"C{n}4", "22u", vout, "GND")


def buck_1v2(d, n):
    d.group("+1V2 for the retimers: TLV62569 +3V3 -> +1V2", "", anchor=f"U{n}")
    d.add(f"U{n}", "Regulator_Switching:TLV62569DBV", "TLV62569", "Package_TO_SOT_SMD:SOT-23-5",
          pins={"VIN": "+3V3", "EN": "+3V3", "GND": "GND", "SW": f"BUCK{n}_SW", "FB": f"BUCK{n}_FB"},
          fields=LDO_FIELDS)
    cap(d, f"C{n}0", "4.7u", "+3V3", "GND", near=f"U{n}.4")
    ind(d, f"L{n}", "2.2u", f"BUCK{n}_SW", "+1V2")
    res(d, f"R{n}0", "100k", "+1V2", f"BUCK{n}_FB")
    res(d, f"R{n}1", "100k", f"BUCK{n}_FB", "GND")
    cap(d, f"C{n}3", "22u", "+1V2", "GND")
    cap(d, f"C{n}4", "22u", "+1V2", "GND")


def build(d):
    d.sheet("power", "power.kicad_sch", "Power: VLINK -> 3V3 -> 1V2")
    buck_3v3(d, 1, "VLINK", "+3V3", "10u", "100k", "22k", "+3V3")
    buck_1v2(d, 2)
    d.group("Power flags", "VLINK arrives on the link slots' passive pins; +3V3 / +1V2 leave the inductors. GND is driven by the USB-B "
            "receptacles' GND pins, which KiCad's USB3_B symbol types as power output.")
    pwr_flag(d, "#FLG01", "VLINK")
    pwr_flag(d, "#FLG03", "+3V3")
    pwr_flag(d, "#FLG04", "+1V2")
