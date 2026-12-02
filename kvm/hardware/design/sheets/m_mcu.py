"""Module: STM32G0B1CBT6 (LQFP-48) controller. Link control-bus target (I2C2), local bus controller (I2C1: the two
retimers and the EDID I2C mux), the select lines, buttons, LEDs, host HPD and EDID enables, VBUS / +5V sensing,
ENUM auto-addressing. Pin map = nets.MODULE_MCU_PINS (SPEC §7); check_contract.py checks the netlist against it.

  * Supplies (DS13560 §6.1.6): VDD/VDDA pad 6 and VBAT pad 4 at +3V3, 100n each + 4.7u; VREF+ (pad 5) at +3V3
    with 100n (1u + 100n recommended when the ADC is used for precise readings: the dividers are only thresholds).
  * NRST is PF2 (pad 10): 100n to GND (internal pull-up). Boot from flash: BOOT0 is PA14-BOOT0, read only when
    the nBOOT_SEL option bit says so; the factory default boots from main flash once programmed (RM0444 §2.5).
  * SWD on a TC2030-NL pad set (no part fitted): 1 +3V3, 2 SWDIO, 3 NRST, 4 SWCLK, 5 GND, 6 SWO (not used).
  * ENUM has a 100k pull-down (no upstream board = low). RT_OE has a 100k pull-down: the retimers stay powered
    down until firmware enables them. The control bus (SCL/SDA) and INT_N are pulled up once, on the base.
"""

import nets
from sheets.parts import cap, led, res

MCU_SYM = "MCU_ST_STM32G0:STM32G0B1CBTx"
MCU_FP = "Package_QFP:LQFP-48_7x7mm_P0.5mm"
MCU_FIELDS = {"MPN": "STM32G0B1CBT6", "Manufacturer": "STMicroelectronics", "LCSC": ""}


def mcu_pins(ports):
    pins = {nets.MODULE_MCU_PIN_NUMBER.get(g, g): n for g, n in nets.module_mcu_pins(ports).items()}
    pins.update({"VDD": "+3V3", "VBAT": "+3V3", "VREF+": "+3V3", "VSS": "GND"})
    return pins


def build(d):
    d.sheet("mcu", "mcu.kicad_sch", "Controller: STM32G0B1")
    d.group("STM32G0B1CBT6", "Pin map: nets.MODULE_MCU_PINS (SPEC §7). Internal HSI16 oscillator: PF0/PF1 free.",
            anchor="U80")
    d.add("U80", MCU_SYM, "STM32G0B1CBT6", MCU_FP, pins=mcu_pins(d.ports), fields=MCU_FIELDS)
    cap(d, "C80", "100n", "+3V3", "GND", near="U80.6")
    cap(d, "C81", "4.7u", "+3V3", "GND", near="U80.6")
    cap(d, "C82", "100n", "+3V3", "GND", near="U80.4")
    cap(d, "C83", "100n", "+3V3", "GND", near="U80.5")
    cap(d, "C84", "100n", "MCU_NRST", "GND", near="U80.10")

    d.group("SWD (TC2030-NL pads)", "", anchor="J80")
    d.add("J80", "Connector_Generic:Conn_01x06", "SWD", "Connector:Tag-Connect_TC2030-IDC-NL_2x03_P1.27mm_Vertical",
          pins={"1": "+3V3", "2": "SWDIO", "3": "MCU_NRST", "4": "SWCLK", "5": "GND", "6": None},
          in_bom=False, description="Tag-Connect TC2030-IDC-NL footprint (no part)")

    d.group("Local I2C bus pull-ups (retimers, EDID mux)", "4.7k to +3V3, 100 kHz / 400 kHz.")
    res(d, "R80", "4.7k", "+3V3", "LOC_SCL")
    res(d, "R81", "4.7k", "+3V3", "LOC_SDA")

    d.group("Defaults while the MCU is in reset", "")
    res(d, "R82", "100k", "ENUM", "GND")
    res(d, "R83", "100k", "RT_OE", "GND")

    d.group("Status LED", "LED_STAT high = on, 1k (about 1 mA).")
    res(d, "R84", "1k", "LED_STAT", "LED_STAT_A")
    led(d, "D80", "LED_STAT_A", "GND")
