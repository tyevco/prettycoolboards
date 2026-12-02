"""Base: ESP32-S3-MINI-1 controller. Link control-bus controller (I2C, 100 kHz down the chain), local bus to the
base retimers and the monitor DDC taps, the chain's ENUM start, the selector buttons, status LEDs and the wired
remote / footswitch jack. Pin map = nets.BASE_MCU_PINS (SPEC §7); check_contract.py checks it.

  * Support circuit as the caliper (Espressif HW design guidelines): 22u + 100n at 3V3, EN 10k / 1u reset delay,
    GPIO0 10k pull-up with a BOOT button (ROM download). IO45 / IO46 are unused straps: their internal pull-downs
    give the required 0 at reset. IO3 (INT_N, 10k pull-up) is the JTAG-source strap, ignored with the eFuse unburnt.
  * Control bus SCL/SDA: 2.2k pull-ups to +3V3, once for the whole chain (eight module targets, about 300 mm of
    bridge and board). INT_N: 10k pull-up (open drain from every module).
  * Remote jack (3.5 mm TRS): tip and ring are two switches to the sleeve (GND); a one-button footswitch shorts
    tip only. 10k pull-ups + 100n, so a plugged-in mono plug (ring shorted to sleeve) reads as "ring held" and the
    firmware ignores a ring held at boot.
"""

import nets
from sheets.parts import button, cap, led, res

MCU_SYM = "RF_Module:ESP32-S3-MINI-1"
MCU_FP = "RF_Module:ESP32-S2-MINI-1"
MCU_FIELDS = {"MPN": "ESP32-S3-MINI-1-N4R2", "Manufacturer": "Espressif Systems", "LCSC": "C3013941"}


def mcu_pins():
    pins = dict(nets.BASE_MCU_PINS)
    pins.update({g: None for g in nets.BASE_MCU_UNUSED})
    return pins


def build(d):
    d.sheet("mcu", "mcu.kicad_sch", "Controller: ESP32-S3, selector, remote jack")
    d.group("ESP32-S3-MINI-1-N4R2", "Pin map: nets.BASE_MCU_PINS (SPEC §7). Antenna end over the board edge.",
            anchor="U10")
    d.add("U10", MCU_SYM, "ESP32-S3-MINI-1-N4R2", MCU_FP, pins=mcu_pins(), fields=MCU_FIELDS)
    cap(d, "C10", "22u", "+3V3", "GND", near="U10.3")
    cap(d, "C11", "100n", "+3V3", "GND", near="U10.3")

    d.group("EN reset delay and BOOT", "R 10k / C 1u on EN; GPIO0 10k pull-up, SW10 = ROM download.")
    res(d, "R10", "10k", "+3V3", "MCU_EN")
    cap(d, "C12", "1u", "MCU_EN", "GND")
    res(d, "R11", "10k", "+3V3", "BOOT_N")
    button(d, "SW10", "BOOT", "BOOT_N")

    d.group("Bus pull-ups", "Control bus 2.2k (whole chain), local bus 4.7k, INT_N 10k.")
    res(d, "R12", "2.2k", "+3V3", "SCL")
    res(d, "R13", "2.2k", "+3V3", "SDA")
    res(d, "R14", "4.7k", "+3V3", "LOC_SCL")
    res(d, "R15", "4.7k", "+3V3", "LOC_SDA")
    res(d, "R16", "10k", "+3V3", "INT_N")
    res(d, "R17", "100k", "RT_OE", "GND")

    d.group("Selector buttons: previous / next host", "Active low, 10k pull-up + 100n.")
    for i, (net, name) in enumerate((("BTN_PREV", "PREV"), ("BTN_NEXT", "NEXT"))):
        res(d, f"R2{i}", "10k", "+3V3", net)
        cap(d, f"C2{i}", "100n", net, "GND")
        button(d, f"SW2{i}", name, net)

    d.group("Status LEDs", "LED_A: power / chain OK; LED_B: activity. 1k each.")
    for i, net in enumerate(("LED_A", "LED_B")):
        res(d, f"R2{i + 2}", "1k", net, f"{net}_AN")
        led(d, f"D2{i}", f"{net}_AN", "GND")

    d.group("Remote / footswitch jack (J20, 3.5 mm TRS)", "Tip and ring to the sleeve; 10k + 100n each.",
            anchor="J20")
    d.add("J20", "Connector_Audio:AudioJack3", "REMOTE", "Connector_Audio:Jack_3.5mm_CUI_SJ1-3523N_Horizontal",
          pins={"S": "GND", "T": "REMOTE_TIP", "R": "REMOTE_RING"},
          fields={"MPN": "SJ1-3523N", "Manufacturer": "CUI Devices", "LCSC": ""})
    res(d, "R24", "10k", "+3V3", "REMOTE_TIP")
    cap(d, "C24", "100n", "REMOTE_TIP", "GND")
    res(d, "R25", "10k", "+3V3", "REMOTE_RING")
    cap(d, "C25", "100n", "REMOTE_RING", "GND")

    d.group("Power flags", "DDC_TAPh is the tap PCA9306's VREF2 supply node (200k from +5V), drawn as a rail.")
    d.power("DDC_TAP1", "DDC_TAP2")
    for h in (1, 2):
        d.add(f"#FLG{h}2", "power:PWR_FLAG", "PWR_FLAG", "", pins={"1": f"DDC_TAP{h}"}, in_bom=False,
              on_board=False, rot=90)
