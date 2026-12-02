"""Base: the console's USB 3 hub. A VL817-Q7 whose upstream port is the link (the selected host, through every
module's select tree and redriver) and whose four downstream ports are USB 3 type A receptacles for the keyboard,
mouse and other devices. See SPEC.md §5.2.

  * Upstream: SSTX0 -> 100n AC caps -> SS_TX (link); SS_RX (link) -> SSRX0 (AC coupled by module 1's redriver
    caps); HSD0 <-> USB_D. VBUSDET (3.3 V max) = HUB_VBUS from the ESP32: the firmware raises it when the selected
    host's VBUS is present and drops it for about 100 ms on every switch, so the hub disconnects and the new host
    enumerates it from scratch. RESET# = HUB_RST_N (10k pull-up, 1u). EXTPWRON 10k to +3V3 (self-powered).
    TESTEN to GND. SSREXT 6.04k 1 % to GND. 25 MHz crystal (12 pF load: 18 pF caps).
  * Supplies (datasheet Pin Descriptions): internal 5 V -> 1.1 V buck (VCC5I, LX -> 4.7 uH -> +1V1_HUB, VCC11FB
    sense, 10 uF) and 5 V -> 3.3 V LDO (VCC5LDO, VCC33O -> +3V3_HUB, 4.7 uF). +1V1_HUB feeds VCC11 / VCCD,
    +3V3_HUB feeds VCC33 / VCC33D. 100n at the pin groups.
  * Downstream ports: TPS2051C (0.5 A continuous, SLVSAU6) per port, EN = USBPEn, ~FLT -> USBOCn (10k pull-up to
    +3V3_HUB), 22u + 100n on each VBUS. SSTXn -> 100n -> the receptacle's SSTX (host-side transmit); SSRXn from
    the receptacle (the device's caps). ESD: TPD4E05U06 on the SuperSpeed pairs, USBLC6-2SC6 on D+/D- and VBUS.
    500 mA per port (2 A total on +5V): USB 3's 900 mA is not offered in rev A.
"""

from sheets.parts import cap, esd4, ind, res
from sheets.symbols import VL817, VL817_FIELDS

SYMBOLS = [VL817]
USB3A_FP = "Connector_USB:USB3_A_Molex_48393-001"
USB3A_FIELDS = {"MPN": "48393-0003", "Manufacturer": "Molex", "LCSC": ""}
SW_FIELDS = {"MPN": "TPS2051CDBVR", "Manufacturer": "Texas Instruments", "LCSC": ""}
XTAL_FIELDS = {"MPN": "X322525MOB4SI", "Manufacturer": "YXC Crystal Oscillators", "LCSC": ""}


def build(d):
    d.sheet("usb", "usb.kicad_sch", "USB: VL817 hub, four downstream ports")
    d.group("Hub: VL817-Q7", "Upstream = the link; downstream = J51..J54.", anchor="U50")
    pins = {"SSTX0+": "HUB_TX0_P", "SSTX0-": "HUB_TX0_N", "SSRX0+": "SS_RX_P", "SSRX0-": "SS_RX_N",
            "HSD0+": "USB_D_P", "HSD0-": "USB_D_N", "VBUSDET": "HUB_VBUS", "EXTPWRON": "HUB_EXTPWR",
            "~{RESET}": "HUB_RST_N", "TESTEN": "GND", "SSXI": "HUB_XI", "SSXO": "HUB_XO", "SSREXT": "HUB_REXT",
            "VCC5I": "+5V", "LX": "HUB_LX", "VCC11FB": "+1V1_HUB", "VCC5LDO": "+5V", "VCC33O": "+3V3_HUB",
            "GPIO1/SMDAT": None, "GPIO2/SMCLK": None, "GPIOA": None, "GPIOB": None,
            "VCC33": "+3V3_HUB", "VCC33D": "+3V3_HUB", "VCC11": "+1V1_HUB", "VCCD": "+1V1_HUB", "GND": "GND"}
    for n in range(1, 5):
        pins.update({f"SSTX{n}+": f"HUB_TX{n}_P", f"SSTX{n}-": f"HUB_TX{n}_N", f"SSRX{n}+": f"DS{n}_SSRX_P",
                     f"SSRX{n}-": f"DS{n}_SSRX_N", f"HSD{n}+": f"DS{n}_D_P", f"HSD{n}-": f"DS{n}_D_N",
                     f"USBPE{n}": f"DS{n}_PE", f"USBOC{n}": f"DS{n}_OC_N", f"USBLED{n}": None})
    d.add("U50", "kvm:VL817-Q7", "VL817-Q7", VL817["footprint"], pins=pins, fields=VL817_FIELDS)
    cap(d, "C500", "100n", "HUB_TX0_P", "SS_TX_P")
    cap(d, "C501", "100n", "HUB_TX0_N", "SS_TX_N")
    res(d, "R500", "6.04k", "HUB_REXT", "GND")
    res(d, "R501", "10k", "+3V3", "HUB_RST_N")
    cap(d, "C502", "1u", "HUB_RST_N", "GND")
    res(d, "R502", "10k", "+3V3", "HUB_EXTPWR")

    d.group("25 MHz crystal", "", anchor="Y50")
    d.add("Y50", "Device:Crystal_GND24", "25MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
          pins={"1": "HUB_XI", "3": "HUB_XO", "2": "GND", "4": "GND"}, fields=XTAL_FIELDS)
    cap(d, "C503", "18p C0G", "HUB_XI", "GND")
    cap(d, "C504", "18p C0G", "HUB_XO", "GND")

    d.group("Hub supplies: internal 1.1 V buck and 3.3 V LDO", "", anchor="L50")
    ind(d, "L50", "4.7u", "HUB_LX", "+1V1_HUB")
    cap(d, "C505", "10u", "+1V1_HUB", "GND")
    cap(d, "C506", "4.7u", "+3V3_HUB", "GND", near="U50.21")
    cap(d, "C507", "10u", "+5V", "GND", near="U50.38")
    for i, (net, pin) in enumerate((("+3V3_HUB", "6"), ("+3V3_HUB", "52"), ("+3V3_HUB", "29"),
                                    ("+1V1_HUB", "3"), ("+1V1_HUB", "49"), ("+1V1_HUB", "9"))):
        cap(d, f"C58{i}", "100n", net, "GND", near=f"U50.{pin}")

    for n in range(1, 5):
        d.group(f"Downstream port {n}: J5{n} (USB 3 type A), TPS2051C U5{n}", "", anchor=f"J5{n}")
        d.add(f"U5{n}", "Power_Management:TPS2051CDBV", "TPS2051C", "Package_TO_SOT_SMD:SOT-23-5",
              pins={"IN": "+5V", "GND": "GND", "EN": f"DS{n}_PE", "OUT": f"DS{n}_VBUS", "~{FLT}": f"DS{n}_OC_N"},
              fields=SW_FIELDS)
        res(d, f"R5{n}0", "10k", "+3V3_HUB", f"DS{n}_OC_N")
        cap(d, f"C5{n}0", "100n", "+5V", "GND", near=f"U5{n}.5")
        cap(d, f"C5{n}1", "22u", f"DS{n}_VBUS", "GND")
        cap(d, f"C5{n}2", "100n", f"HUB_TX{n}_P", f"DS{n}_SSTX_P")
        cap(d, f"C5{n}3", "100n", f"HUB_TX{n}_N", f"DS{n}_SSTX_N")
        d.add(f"J5{n}", "Connector:USB3_A", "USB3_A", USB3A_FP,
              pins={"VBUS": f"DS{n}_VBUS", "D-": f"DS{n}_D_N", "D+": f"DS{n}_D_P", "GND": "GND", "DRAIN": "GND",
                    "SHIELD": "GND", "SSTX-": f"DS{n}_SSTX_N", "SSTX+": f"DS{n}_SSTX_P",
                    "SSRX-": f"DS{n}_SSRX_N", "SSRX+": f"DS{n}_SSRX_P"},
              description="USB 3.0 type A receptacle, right angle", fields=USB3A_FIELDS)
        esd4(d, f"D5{n}1", f"DS{n}_SSTX_P", f"DS{n}_SSTX_N", f"DS{n}_SSRX_P", f"DS{n}_SSRX_N")
        d.add(f"D5{n}2", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
              pins={"1": f"DS{n}_D_P", "6": f"DS{n}_D_P", "3": f"DS{n}_D_N", "4": f"DS{n}_D_N",
                    "5": f"DS{n}_VBUS", "2": "GND"},
              fields={"MPN": "USBLC6-2SC6", "Manufacturer": "STMicroelectronics", "LCSC": "C7519"})

    d.group("Power flags", "+1V1_HUB leaves the hub's buck inductor.")
    d.add("#FLG50", "power:PWR_FLAG", "PWR_FLAG", "", pins={"1": "+1V1_HUB"}, in_bom=False, on_board=False, rot=90)
