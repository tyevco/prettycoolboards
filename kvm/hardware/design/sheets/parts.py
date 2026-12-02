"""Shared footprints, BOM fields and small helpers for the KVM sheets (one place to fix an LCSC code).

The jellybean rows come from caliper/hardware/design/sheets/parts.py. An empty LCSC code means the part is chosen
(MPN) but its LCSC code is not checked yet: release.py's lcsc_check fills and checks them before any order
(SPEC.md §12).
"""

R0402 = "Resistor_SMD:R_0402_1005Metric"
C0402 = "Capacitor_SMD:C_0402_1005Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
LED0603 = "LED_SMD:LED_0603_1608Metric"

SAMSUNG = "Samsung Electro-Mechanics"
UNIROYAL = "UNI-ROYAL"
FH = "FH (Guangdong Fenghua)"

# The second video head is an assembly variant: its parts carry this field (tools/fab.py VARIANT_FIELD).
HEAD2 = {"Variants": "2H"}

# value -> (MPN, Manufacturer, LCSC)
RES = {
    "0R": ("0402WGF0000TCE", UNIROYAL, "C17168"),
    "1k": ("0402WGF1001TCE", UNIROYAL, "C11702"),
    "2k": ("0402WGF2001TCE", UNIROYAL, "C4109"),
    "2.2k": ("0402WGF2201TCE", UNIROYAL, "C25879"),
    "4.7k": ("0402WGF4701TCE", UNIROYAL, "C25900"),
    "5.1k": ("0402WGF5101TCE", UNIROYAL, "C25905"),
    "6.04k": ("0402WGF6041TCE", UNIROYAL, ""),          # VL817 SSREXT, 1 %
    "7.06k": ("0402WGF7061TCE", UNIROYAL, ""),          # TMDS181 VSadj, 1 %
    "10k": ("0402WGF1002TCE", UNIROYAL, "C25744"),
    "13.7k": ("0402WGF1372TCE", UNIROYAL, ""),
    "22k": ("0402WGF2202TCE", UNIROYAL, "C25768"),
    "100k": ("0402WGF1003TCE", UNIROYAL, "C25741"),
    "200k": ("0402WGF2003TCE", UNIROYAL, "C25764"),
}
CAP = {
    "18p C0G": ("0402CG180J500NT", FH, "C1549", C0402),
    "100n": ("CL05B104KO5NNNC", SAMSUNG, "C1525", C0402),
    "1u": ("CL05A105KA5NQNC", SAMSUNG, "C52923", C0402),
    "4.7u": ("CL10A475KO8NNNC", SAMSUNG, "C19666", C0603),
    "10u": ("CL10A106KP8NNNC", SAMSUNG, "C19702", C0603),
    "22u": ("CL10A226MQ8NRNC", SAMSUNG, "C59461", C0603),
    "10u/25V": ("CL10A106MA8NRNC", SAMSUNG, "C96446", C0603),
    "2.2u/25V": ("CC0805KKX7R8BB225", "YAGEO", "C277470", C0805),
}
# value -> (MPN, Manufacturer, LCSC, footprint)
IND = {
    "2.2u": ("SWPA4030S2R2MT", "Sunlord", "", "Inductor_SMD:L_Sunlord_SWPA4030S"),
    "4.7u": ("SWPA4030S4R7MT", "Sunlord", "", "Inductor_SMD:L_Sunlord_SWPA4030S"),
    "10u": ("SWPA6045S100MT", "Sunlord", "", "Inductor_SMD:L_Sunlord_SWPA6045S"),
    "15u": ("SWPA6045S150MT", "Sunlord", "", "Inductor_SMD:L_Sunlord_SWPA6045S"),
}


def _f(fields, extra):
    out = dict(fields)
    out.update(extra or {})
    return out


def res(d, ref, value, a, b, fp=R0402, extra=None, **kw):
    mpn, mfr, lcsc = RES[value]
    return d.add(ref, "Device:R", value, fp, pins={"1": a, "2": b},
                 fields=_f({"MPN": mpn, "Manufacturer": mfr, "LCSC": lcsc}, extra), **kw)


def cap(d, ref, value, a, b, extra=None, **kw):
    mpn, mfr, lcsc, fp = CAP[value]
    return d.add(ref, "Device:C", value, fp, pins={"1": a, "2": b},
                 fields=_f({"MPN": mpn, "Manufacturer": mfr, "LCSC": lcsc}, extra), **kw)


def ind(d, ref, value, a, b, extra=None, **kw):
    mpn, mfr, lcsc, fp = IND[value]
    return d.add(ref, "Device:L", value, fp, pins={"1": a, "2": b},
                 fields=_f({"MPN": mpn, "Manufacturer": mfr, "LCSC": lcsc}, extra), **kw)


def led(d, ref, net_a, net_k, color="green", extra=None, **kw):
    parts = {"green": ("KT-0603G", "Hubei KENTO Elec", ""), "white": ("KT-0603W", "Hubei KENTO Elec", "")}
    mpn, mfr, lcsc = parts[color]
    return d.add(ref, "Device:LED", color, LED0603, pins={"1": net_k, "2": net_a},
                 fields=_f({"MPN": mpn, "Manufacturer": mfr, "LCSC": lcsc}, extra), **kw)


BTN_FP = "Button_Switch_SMD:SW_SPST_TS-1088-xR020"
BTN_FIELDS = {"MPN": "TS-1088-AR02016", "Manufacturer": "XUNPU", "LCSC": "C720477"}


def button(d, ref, name, net, extra=None, **kw):
    return d.add(ref, "Switch:SW_Push", name, BTN_FP, pins={"1": net, "2": "GND"},
                 datasheet="https://www.lcsc.com/datasheet/C720477.pdf",
                 description="Tactile switch SPST-NO 3.9x2.9x2.0 mm, SMD", fields=_f(BTN_FIELDS, extra), **kw)


def pwr_flag(d, ref, net):
    d.add(ref, "power:PWR_FLAG", "PWR_FLAG", "", pins={"1": net}, in_bom=False, on_board=False, rot=90)


ESD4_FIELDS = {"MPN": "TPD4E05U06DQAR", "Manufacturer": "Texas Instruments", "LCSC": ""}
ESD4_FP = "Package_SON:USON-10_2.5x1.0mm_P0.5mm"


def esd4(d, ref, a, b, c, e, extra=None, through=True, **kw):
    """TPD4E05U06 (DQA): four channels, D1+/D1-/D2+/D2-. On high-speed pairs (`through`) the pairs run straight
    through the package: TI's pin table gives the NC pins (not connected inside) for "optional straight-through
    routing", so each sits on the net of the channel opposite it (10 = 1, 9 = 2, 7 = 4, 6 = 5) and the board's traces
    cross pad to pad. On slow lines (DDC, HPD, +5V) the NC pins stay open."""
    nc = {"10": a, "9": b, "7": c, "6": e} if through else {"10": None, "9": None, "7": None, "6": None}
    return d.add(ref, "Power_Protection:TPD4E05U06DQA", "TPD4E05U06", ESD4_FP,
                 pins={"1": a, "2": b, "4": c, "5": e, "3": "GND", "8": "GND", **nc},
                 fields=_f(ESD4_FIELDS, extra), **kw)
