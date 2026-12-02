"""Module: one sheet per video head. Host HDMI inputs with ESD, the (N+1):1 TS3DV642 select tree (hosts plus the
downstream link) and the TMDS181 retimer that drives the upstream link. See SPEC.md §5.

  * Tree (nets.mux_tree): 2-port P1|P2 -> M1, M1|DN -> retimer; 4-port P1|P2, P3|P4, M1|M2, M3|DN. TS3DV642 SEL1
    is tied high (all channels follow SEL2: L = port A, H = port B, SCDS355 Table 1); EN tied high. D0-D2 carry the
    TMDS data lanes, D3 the clock. Each switch's DDC channel follows its TMDS lanes, so the selected host's DDC
    reaches the retimer's source-side DDC (SCL_SRC/SDA_SRC). The HPD and CEC channels are not used: the module MCU
    drives each host's HPD itself (SPEC §6), and CEC is not switched in rev A.
  * TMDS181 in I2C mode (I2C_EN/PIN high) on the module's local bus: A1 low, A0 (EQ_SEL/A0) low on head 1 (0x5E),
    high on head 2 (0x5D). PRE_SEL, TX_TERM_CTL, SWAP/POL and SIG_EN float (defaults; I2C sets EQ, swing and
    termination). VSadj 7.06k 1 % to GND (SLASE75D §8.2.2). HPD_SNK takes the monitor's HPD from the base (the link
    net Hh_HPD); low puts the retimer in power-down. HPD_SRC is not used. OE = RT_OE from the MCU.
  * The sink-side DDC (toward the base) is one hop segment: its 4.7k pull-ups to +3V3 are here.
  * Host inputs are DC coupled: the TS3DV642 passes 0-5.5 V and the TMDS181 terminates its inputs to its 3.3 V VCC
    (an HDMI sink's termination), so the host's current-mode drivers see a standard sink.
"""

from sheets.parts import HEAD2, cap, esd4, res
from sheets.symbols import (HD3SS3212, TMDS181, TMDS181_FIELDS, TS3DV642, TS3DV642_FIELDS, TS3USB221A,  # noqa
                            TUSB522P, VL817)

import nets

SYMBOLS = [TMDS181, TS3DV642]

HDMI_FP = "Connector_Video:HDMI_A_Molex_208658-1001_Horizontal"
HDMI_FIELDS = {"MPN": "2086581001", "Manufacturer": "Molex", "LCSC": ""}
CH = ["D0_P", "D0_N", "D1_P", "D1_N", "D2_P", "D2_N", "CK_P", "CK_N", "SCL", "SDA"]
MUX_A = {"D0_P": "D0+A", "D0_N": "D0-A", "D1_P": "D1+A", "D1_N": "D1-A", "D2_P": "D2+A", "D2_N": "D2-A",
         "CK_P": "D3+A", "CK_N": "D3-A", "SCL": "SCL_A", "SDA": "SDA_A"}
MUX_B = {k: v.replace("A", "B") if k not in ("SCL", "SDA") else v[:-1] + "B" for k, v in MUX_A.items()}
MUX_C = {k: v[:-1] if k not in ("SCL", "SDA") else v[:-2] for k, v in MUX_A.items()}


def src(h, name, ch):
    """Net of channel `ch` of tree node `name` on head h."""
    if name.startswith("P"):
        return f"H{h}{name}_{ch}"
    if name == "DN":
        return f"DN_H{h}_{ch}"
    if name == "COM":
        return f"H{h}_RX_{ch}"
    return f"H{h}_{name}_{ch}"


def host_port(d, h, p, x):
    base = f"H{h}P{p}"
    d.group(f"Host {p}: HDMI input (J{h}0{p}) with ESD",
            f"TMDS lanes and DDC to the select tree; HPD from the MCU (HPD{p}) through 1k; +5V only senses the host"
            + (" (H5V_DET divider, head 1)." if h == 1 else "."), anchor=f"J{h}0{p}")
    d.add(f"J{h}0{p}", "Connector:HDMI_A", "HDMI_A", HDMI_FP,
          pins={"1": f"{base}_D2_P", "3": f"{base}_D2_N", "4": f"{base}_D1_P", "6": f"{base}_D1_N",
                "7": f"{base}_D0_P", "9": f"{base}_D0_N", "10": f"{base}_CK_P", "12": f"{base}_CK_N",
                "2": "GND", "5": "GND", "8": "GND", "11": "GND", "17": "GND", "SH": "GND",
                "13": None, "14": None, "15": f"{base}_SCL", "16": f"{base}_SDA", "18": f"{base}_5V",
                "19": f"{base}_HPD"},
          description="HDMI type A receptacle, right angle, SMT + through-hole shell", fields={**HDMI_FIELDS, **x})
    esd4(d, f"D{h}{p}1", f"{base}_D2_P", f"{base}_D2_N", f"{base}_D1_P", f"{base}_D1_N", extra=x,
         near=f"J{h}0{p}.1")
    esd4(d, f"D{h}{p}2", f"{base}_D0_P", f"{base}_D0_N", f"{base}_CK_P", f"{base}_CK_N", extra=x,
         near=f"J{h}0{p}.7")
    esd4(d, f"D{h}{p}3", f"{base}_SCL", f"{base}_SDA", f"{base}_HPD", f"{base}_5V", extra=x, through=False,
         near=f"J{h}0{p}.15")
    res(d, f"R{h}{p}1", "1k", f"HPD{p}", f"{base}_HPD", extra=x, near=f"J{h}0{p}.19")
    if h == 1:
        res(d, f"R{h}{p}2", "100k", f"{base}_5V", f"H5V_DET{p}", extra=x)
        res(d, f"R{h}{p}3", "100k", f"H5V_DET{p}", "GND", extra=x)


def mux(d, h, k, a, b, sel, out, x):
    ref = f"U{h}0{k}"
    d.group(f"Select {k}: {a} | {b} -> {out} ({sel}: L = {a}, H = {b})", "", anchor=ref)
    pins = {"VCC": "+3V3", "GND": "GND", "EN": "+3V3", "SEL1": "+3V3", "SEL2": sel,
            "HPD": None, "CEC": None, "HPD_A": None, "CEC_A": None, "HPD_B": None, "CEC_B": None, "NC9": None, "NC30": None}
    for ch in CH:
        pins[MUX_A[ch]] = src(h, a, ch)
        pins[MUX_B[ch]] = src(h, b, ch)
        pins[MUX_C[ch]] = src(h, out, ch)
    d.add(ref, "kvm:TS3DV642", "TS3DV642", TS3DV642["footprint"], pins=pins, fields={**TS3DV642_FIELDS, **x})
    cap(d, f"C{h}0{k}", "100n", "+3V3", "GND", extra=x, near=f"{ref}.1")


def retimer(d, h, x):
    ref = f"U{h}10"
    d.group(f"Retimer: TMDS181 (I2C 0x{nets.TMDS181_ADDR[h]:02X}) -> upstream link, head {h}",
            "VCC 3.3 V (150 mA max), VDD 1.2 V (350 mA max): 100n at every supply pin, 10u per rail.\n"
            "Sink-side DDC Hh_SCL/SDA is one hop segment: 4.7k pull-ups to +3V3 here.", anchor=ref)
    pins = {"IN_D0p": src(h, "COM", "D0_P"), "IN_D0n": src(h, "COM", "D0_N"),
            "IN_D1p": src(h, "COM", "D1_P"), "IN_D1n": src(h, "COM", "D1_N"),
            "IN_D2p": src(h, "COM", "D2_P"), "IN_D2n": src(h, "COM", "D2_N"),
            "IN_CLKp": src(h, "COM", "CK_P"), "IN_CLKn": src(h, "COM", "CK_N"),
            "SCL_SRC": src(h, "COM", "SCL"), "SDA_SRC": src(h, "COM", "SDA"), "HPD_SRC": None,
            "OUT_D0p": f"H{h}_D0_P", "OUT_D0n": f"H{h}_D0_N", "OUT_D1p": f"H{h}_D1_P", "OUT_D1n": f"H{h}_D1_N",
            "OUT_D2p": f"H{h}_D2_P", "OUT_D2n": f"H{h}_D2_N", "OUT_CLKp": f"H{h}_CK_P", "OUT_CLKn": f"H{h}_CK_N",
            "SCL_SNK": f"H{h}_SCL", "SDA_SNK": f"H{h}_SDA", "HPD_SNK": f"H{h}_HPD",
            "SCL_CTL": "LOC_SCL", "SDA_CTL": "LOC_SDA", "I2C_EN/PIN": "+3V3", "OE": "RT_OE",
            "EQ_SEL/A0": "GND" if h == 1 else "+3V3", "A1": "GND", "VSadj": f"H{h}_VSADJ",
            "TX_TERM_CTL": None, "PRE_SEL": None, "SIG_EN": None, "SWAP/POL": None, "SPDIF_IN": None,
            "ARC_OUT": None, "NC18": None, "NC40": None, "VCC": "+3V3", "VDD": "+1V2", "GND": "GND"}
    d.add(ref, "kvm:TMDS181", "TMDS181", TMDS181["footprint"], pins=pins, fields={**TMDS181_FIELDS, **x})
    res(d, f"R{h}90", "7.06k", f"H{h}_VSADJ", "GND", extra=x)
    for i, pin in enumerate(("13", "43")):
        cap(d, f"C{h}9{i}", "100n", "+3V3", "GND", extra=x, near=f"{ref}.{pin}")
    cap(d, f"C{h}92", "10u", "+3V3", "GND", extra=x, near=f"{ref}.13")
    for i, pin in enumerate(("14", "23", "37", "48")):
        cap(d, f"C{h}{93 + i}", "100n", "+1V2", "GND", extra=x, near=f"{ref}.{pin}")
    cap(d, f"C{h}97", "10u", "+1V2", "GND", extra=x, near=f"{ref}.14")
    res(d, f"R{h}91", "4.7k", "+3V3", f"H{h}_SCL", extra=x)
    res(d, f"R{h}92", "4.7k", "+3V3", f"H{h}_SDA", extra=x)


def build(d):
    # each host's HDMI +5V is a supply rail of that host (J pin 18 is a power input): drawn with power symbols
    d.power(*[f"H{h}P{p}_5V" for h in range(1, d.heads + 1) for p in range(1, d.ports + 1)])
    for h in range(1, d.heads + 1):
        x = HEAD2 if h == 2 else {}
        title = f"Video head {h}: {d.ports} host HDMI inputs, select tree, retimer" + (" (variant 2H)" if h == 2 else "")
        d.sheet(f"hdmi{h}", f"hdmi{h}.kicad_sch", title)
        for p in range(1, d.ports + 1):
            host_port(d, h, p, x)
        for k, (a, b, sel, out) in enumerate(nets.mux_tree(d.ports), start=1):
            mux(d, h, k, a, b, sel, out, x)
        retimer(d, h, x)
