"""Base: one sheet per video head. The link's video (from module 1's retimer) is retimed once more by a TMDS181
and leaves on the monitor's HDMI connector. See SPEC.md §5.

  * TMDS181 strapped as on the modules (I2C mode, head 1 0x5E / head 2 0x5D on the base local bus, VSadj 7.06k).
    The source-side DDC (SCL_SRC/SDA_SRC) is the link's Hh_SCL/SDA hop segment (pulled up on module 1); the
    sink-side DDC is the monitor's: 2k pull-ups to +5V, as an HDMI source must have (HDMI 1.4b §8.4.1).
  * Monitor HPD (5 V) goes straight to HPD_SNK (the retimer powers down without a sink) and, through 10k / 22k, to
    the ESP32 (MON_HPDh). The ESP32 drives the link's Hh_HPD (to every module's retimers) from it.
  * Monitor +5V (pin 18): +5V through a B5819W Schottky (no back-feed from a powered monitor), 55 mA minimum.
  * DDC tap: a PCA9306 joins the base local bus to the monitor's DDC while DDC_TAPh is high, so the ESP32 reads the
    monitor's EDID (and its SCDC status). EN/VREF2 are pulled up through 200k to +5V; the ESP32 pulls DDC_TAPh low
    (open drain) except while it reads.
  * ESD: three TPD4E05U06 at the connector (two on TMDS, one on DDC / HPD / +5V).
"""

import nets
from sheets.m_hdmi import TMDS181, TMDS181_FIELDS, HDMI_FIELDS, HDMI_FP
from sheets.parts import HEAD2, cap, esd4, pwr_flag, res

SYMBOLS = [TMDS181]
LVL_FIELDS = {"MPN": "PCA9306DCUR", "Manufacturer": "Texas Instruments", "LCSC": ""}
SCHOTTKY = {"MPN": "B5819W SL", "Manufacturer": "Changjiang Electronics Tech (CJ)", "LCSC": "C8598"}


def build(d):
    d.power(*[f"MON{h}_5V" for h in range(1, d.heads + 1)])      # the monitor's +5V rail (J pin 18, power input)
    for h in range(1, d.heads + 1):
        x = HEAD2 if h == 2 else {}
        m = f"MON{h}"
        d.sheet(f"hdmi{h}", f"hdmi{h}.kicad_sch",
                f"Video head {h}: retimer and monitor output" + (" (variant 2H)" if h == 2 else ""))
        ref = f"U{h}10"
        d.group(f"Retimer: TMDS181 (I2C 0x{nets.TMDS181_ADDR[h]:02X}), link -> monitor", "", anchor=ref)
        d.add(ref, "kvm:TMDS181", "TMDS181", TMDS181["footprint"],
              pins={"IN_D0p": f"H{h}_D0_P", "IN_D0n": f"H{h}_D0_N", "IN_D1p": f"H{h}_D1_P", "IN_D1n": f"H{h}_D1_N",
                    "IN_D2p": f"H{h}_D2_P", "IN_D2n": f"H{h}_D2_N", "IN_CLKp": f"H{h}_CK_P",
                    "IN_CLKn": f"H{h}_CK_N", "SCL_SRC": f"H{h}_SCL", "SDA_SRC": f"H{h}_SDA", "HPD_SRC": None,
                    "OUT_D0p": f"{m}_D0_P", "OUT_D0n": f"{m}_D0_N", "OUT_D1p": f"{m}_D1_P",
                    "OUT_D1n": f"{m}_D1_N", "OUT_D2p": f"{m}_D2_P", "OUT_D2n": f"{m}_D2_N",
                    "OUT_CLKp": f"{m}_CK_P", "OUT_CLKn": f"{m}_CK_N", "SCL_SNK": f"{m}_SCL", "SDA_SNK": f"{m}_SDA",
                    "HPD_SNK": f"{m}_HPD5", "SCL_CTL": "LOC_SCL", "SDA_CTL": "LOC_SDA", "I2C_EN/PIN": "+3V3",
                    "OE": "RT_OE", "EQ_SEL/A0": "GND" if h == 1 else "+3V3", "A1": "GND", "VSadj": f"H{h}_VSADJ",
                    "TX_TERM_CTL": None, "PRE_SEL": None, "SIG_EN": None, "SWAP/POL": None, "SPDIF_IN": None,
                    "ARC_OUT": None, "NC18": None, "NC40": None, "VCC": "+3V3", "VDD": "+1V2", "GND": "GND"},
              fields={**TMDS181_FIELDS, **x})
        res(d, f"R{h}90", "7.06k", f"H{h}_VSADJ", "GND", extra=x)
        for i, pin in enumerate(("13", "43")):
            cap(d, f"C{h}9{i}", "100n", "+3V3", "GND", extra=x, near=f"{ref}.{pin}")
        cap(d, f"C{h}92", "10u", "+3V3", "GND", extra=x, near=f"{ref}.13")
        for i, pin in enumerate(("14", "23", "37", "48")):
            cap(d, f"C{h}{93 + i}", "100n", "+1V2", "GND", extra=x, near=f"{ref}.{pin}")
        cap(d, f"C{h}97", "10u", "+1V2", "GND", extra=x, near=f"{ref}.14")

        d.group(f"Monitor {h}: HDMI output (J{h}01) with ESD", "", anchor=f"J{h}01")
        d.add(f"J{h}01", "Connector:HDMI_A", "HDMI_A", HDMI_FP,
              pins={"1": f"{m}_D2_P", "3": f"{m}_D2_N", "4": f"{m}_D1_P", "6": f"{m}_D1_N", "7": f"{m}_D0_P",
                    "9": f"{m}_D0_N", "10": f"{m}_CK_P", "12": f"{m}_CK_N",
                    "2": "GND", "5": "GND", "8": "GND", "11": "GND", "17": "GND", "SH": "GND",
                    "13": None, "14": None, "15": f"{m}_SCL", "16": f"{m}_SDA", "18": f"{m}_5V", "19": f"{m}_HPD5"},
              fields={**HDMI_FIELDS, **x})
        esd4(d, f"D{h}11", f"{m}_D2_P", f"{m}_D2_N", f"{m}_D1_P", f"{m}_D1_N", extra=x, near=f"J{h}01.1")
        esd4(d, f"D{h}12", f"{m}_D0_P", f"{m}_D0_N", f"{m}_CK_P", f"{m}_CK_N", extra=x, near=f"J{h}01.7")
        esd4(d, f"D{h}13", f"{m}_SCL", f"{m}_SDA", f"{m}_HPD5", f"{m}_5V", extra=x, near=f"J{h}01.15",
             through=False)
        d.add(f"D{h}14", "Device:D_Schottky", "B5819W", "Diode_SMD:D_SOD-123", pins={"1": f"{m}_5V", "2": "+5V"},
              description="1 A 40 V Schottky, SOD-123 (cathode = pin 1 to the monitor's +5V)",
              fields={**SCHOTTKY, **x})
        res(d, f"R{h}11", "2k", "+5V", f"{m}_SCL", extra=x)
        res(d, f"R{h}12", "2k", "+5V", f"{m}_SDA", extra=x)
        res(d, f"R{h}13", "10k", f"{m}_HPD5", f"MON_HPD{h}", extra=x)
        res(d, f"R{h}14", "22k", f"MON_HPD{h}", "GND", extra=x)

        d.group(f"DDC tap {h}: PCA9306, ESP32 reads the monitor's EDID (DDC_TAP{h})", "", anchor=f"U{h}20")
        d.add(f"U{h}20", "Interface:PCA9306", "PCA9306", "Package_SO:VSSOP-8_2.3x2mm_P0.5mm",
              pins={"GND": "GND", "VREF1": "+3V3", "SCL1": "LOC_SCL", "SDA1": "LOC_SDA", "SCL2": f"{m}_SCL",
                    "SDA2": f"{m}_SDA", "VREF2": f"DDC_TAP{h}", "EN": f"DDC_TAP{h}"},
              fields={**LVL_FIELDS, **x})
        res(d, f"R{h}20", "200k", "+5V", f"DDC_TAP{h}", extra=x)
        d.group("Power flags", f"MON{h}_5V leaves the Schottky (DDC_TAP{h}'s flag is on the mcu sheet).")
        pwr_flag(d, f"#FLG{h}1", f"MON{h}_5V")
